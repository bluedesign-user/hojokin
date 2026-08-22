"""
唐津商工会議所 (www.karatsu.or.jp) クローラー

監視対象:
  - トップページのお知らせ一覧: http://www.karatsu.or.jp/

お知らせ一覧のリンクは外部サイト（sagaperch.jp 等）への URL が多い。
DB の重複チェックにより、他クローラーで既通知の URL は再送しない。
"""
import logging
import re
from typing import List, Optional

from bs4 import BeautifulSoup

from crawler.base import BaseCrawler
from storage.db import SubsidyItem
from utils.dates import extract_deadline, normalize_date
from utils.text import clean_title, extract_target_summary, html_to_text, make_summary
from utils.url import is_valid_url, to_absolute

logger = logging.getLogger(__name__)

# ── 設定 ──────────────────────────────────────────────────────────────────────
BASE_URL = "http://www.karatsu.or.jp"
LIST_URL = "http://www.karatsu.or.jp/"

# お知らせブロックのリンクセレクタ（block276 = お知らせ）
NEWS_LINK_SELECTORS = [
    "#block276 a",
    "div[id^='block'] a",
    "ul.news-list li a",
    "div.news-list a",
    "section.news a",
    "div.info-list a",
    "li a",
]

# 日付セレクタ
DATE_SELECTORS = [
    "span.date",
    "p.date",
    "div.date",
    "time",
    "span[class*='date']",
    "p[class*='date']",
]

# 詳細ページのタイトルセレクタ（上から順に試す）
# このサイトの記事タイトルは h3。h1 は全ページ共通のサイト名なので後ろに置く。
# (2026-08-22: h1 を先に見ていたため、記事名ではなく
#  「唐津商工会議所|唐津商工会議所のホームページ」が保存されていた)
DETAIL_TITLE_SELECTORS = [
    "h1.articleTitle",
    "h2.articleTitle",
    "div.detail-title",
    "article h1",
    "main h1",
    "h3",
    "h1",
    "h2",
]

# サイト共通の見出し。記事タイトルではないので採用しない。
SITE_NAME_PATTERNS = [
    re.compile(r"^唐津商工会議所\s*[|｜]"),
    re.compile(r"^唐津商工会議所(のホームページ)?$"),
]

# 詳細ページの本文セレクタ
DETAIL_BODY_SELECTORS = [
    "div.detail-body",
    "div.article-body",
    "div.content-body",
    "article",
    "main",
    "div#main",
]

# 除外する URL パターン（ナビゲーション・アンカーリンク等）
SKIP_URL_PATTERNS = [
    re.compile(r"^#"),
    re.compile(r"javascript:"),
    re.compile(r"karatsu\.or\.jp/$"),       # トップページ自体
    re.compile(r"karatsu\.or\.jp/pages/\d+$"),  # 汎用ページ（詳細なし）
    # 一覧・ページャのリンク。記事ではないので詳細として解析しない
    # (2026-08-22: view=list の一覧 URL が1件として保存されていた)
    re.compile(r"[?&]view=list"),
    re.compile(r"[?&]block\d+_limit="),
]


class KaratsuCCICrawler(BaseCrawler):
    """唐津商工会議所 お知らせクローラー"""

    source_label = "唐津商工会議所"
    list_url = LIST_URL

    def fetch_list(self) -> List[str]:
        """お知らせ一覧からリンク URL を収集する"""
        html = self.fetch_html(LIST_URL)
        if not html:
            logger.warning("一覧ページ取得失敗: %s", LIST_URL)
            return []

        soup = BeautifulSoup(html, "lxml")
        links = self._extract_links(soup)
        logger.debug("[karatsu_cci] %d 件のリンク取得", len(links))

        # 重複除去
        seen: set[str] = set()
        result: List[str] = []
        for u in links:
            clean_u = u.split("#")[0]  # フラグメント除去
            if clean_u and clean_u not in seen:
                seen.add(clean_u)
                result.append(clean_u)

        return result

    def _extract_links(self, soup: BeautifulSoup) -> List[str]:
        """お知らせブロックからリンクを取得する"""
        links: List[str] = []

        # block276 を優先、なければ広範囲に探す
        container = soup.find(id="block276")
        if not container:
            # ページ全体から探すが、ナビゲーション等は除外
            container = soup

        for a in container.find_all("a", href=True):
            href = a["href"]

            # スキップ判定
            if any(p.search(href) for p in SKIP_URL_PATTERNS):
                continue

            abs_url = to_absolute(href, LIST_URL)
            if is_valid_url(abs_url):
                links.append(abs_url)

        return links

    def parse_detail(self, url: str) -> Optional[SubsidyItem]:
        """詳細ページを解析して SubsidyItem を返す"""
        html = self.fetch_html(url)
        if not html:
            return None

        soup = BeautifulSoup(html, "lxml")
        text = html_to_text(html)

        title = self._extract_title(soup, url)
        if not title:
            logger.debug("タイトル取得失敗: %s", url)
            return None

        body_html = self._extract_body_html(soup)
        body_text = html_to_text(body_html) if body_html else text

        published_at = self._extract_date(soup, text)
        deadline = extract_deadline(body_text)
        target_summary = extract_target_summary(body_text)
        summary = make_summary(body_text)

        return SubsidyItem(
            title=clean_title(title),
            url=url,
            source=self.source_label,
            published_at=published_at,
            deadline=deadline,
            target_summary=target_summary,
            summary=summary,
        )

    @staticmethod
    def _is_site_name(text: str) -> bool:
        """サイト共通の見出し（記事タイトルではない）か判定する"""
        return any(p.search(text) for p in SITE_NAME_PATTERNS)

    def _extract_title(self, soup: BeautifulSoup, url: str = "") -> str:
        for selector in DETAIL_TITLE_SELECTORS:
            el = soup.select_one(selector)
            if el:
                text = el.get_text(strip=True)
                if text and len(text) > 3 and not self._is_site_name(text):
                    return text

        # フォールバック: <title>。末尾のサイト名だけを落とす。
        # 以前は最初の「|」以降を全部切っていたため、記事名に「|」が
        # 含まれると本題まで削れていた。
        title_tag = soup.find("title")
        if title_tag:
            t = title_tag.get_text(strip=True)
            t = re.sub(r"\s*[|｜]\s*唐津商工会議所.*$", "", t).strip()
            if t and not self._is_site_name(t):
                return t
        return ""

    def _extract_body_html(self, soup: BeautifulSoup) -> str:
        for selector in DETAIL_BODY_SELECTORS:
            el = soup.select_one(selector)
            if el:
                return str(el)
        return str(soup.body) if soup.body else ""

    def _extract_date(self, soup: BeautifulSoup, full_text: str) -> str:
        for selector in DATE_SELECTORS:
            el = soup.select_one(selector)
            if el:
                raw = el.get("datetime", "") or el.get_text(strip=True)
                normalized = normalize_date(raw)
                if normalized:
                    return normalized
        m = re.search(r"(\d{4})[年/.\-](\d{1,2})[月/.\-](\d{1,2})[日]?", full_text)
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        return ""
