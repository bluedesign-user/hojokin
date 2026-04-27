"""
唐津市役所 (city.karatsu.lg.jp) クローラー

監視対象:
  - 産業支援・産業活性化: https://www.city.karatsu.lg.jp/life/7/40/
  - 商工業:               https://www.city.karatsu.lg.jp/life/7/44/
  - 補助金・助成・手当:   https://www.city.karatsu.lg.jp/life/sub/6/
  - 高齢者・介護助成:     https://www.city.karatsu.lg.jp/kenko/fukushi/koresha/jose/

唐津市の CMS は /page/数字.html 形式の個別記事 URL を使用する。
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
BASE_URL = "https://www.city.karatsu.lg.jp"

LIST_URLS = [
    "https://www.city.karatsu.lg.jp/life/7/40/",                    # 産業支援・産業活性化
    "https://www.city.karatsu.lg.jp/life/7/44/",                    # 商工業
    "https://www.city.karatsu.lg.jp/life/sub/6/",                   # 補助金・助成・手当
    "https://www.city.karatsu.lg.jp/kenko/fukushi/koresha/jose/",   # 高齢者・介護助成
]

# 個別記事の URL パターン（/page/数字.html）
DETAIL_URL_PATTERN = re.compile(r"city\.karatsu\.lg\.jp/page/\d+")

# 詳細ページのタイトルセレクタ
DETAIL_TITLE_SELECTORS = [
    "h1.articleTitle",
    "h2.articleTitle",
    "div.article-title",
    "div#article-body h1",
    "main h1",
    "h1",
    "h2",
]

# 詳細ページの本文セレクタ
DETAIL_BODY_SELECTORS = [
    "div.article-body",
    "div#article-body",
    "div.col-sm-12.col-md-8",
    "article",
    "main",
    "div#main",
]

# 詳細ページの公開日セレクタ
DETAIL_DATE_SELECTORS = [
    "span.update",
    "p.update",
    "div.update",
    "time",
    "p.date",
]


class KaratsuCityCrawler(BaseCrawler):
    """唐津市役所 産業・商工業 情報クローラー"""

    source_label = "唐津市役所"
    list_url = LIST_URLS[0]

    def fetch_list(self) -> List[str]:
        """産業支援・商工業カテゴリから個別記事 URL を収集する"""
        urls: List[str] = []

        for target_url in LIST_URLS:
            html = self.fetch_html(target_url)
            if not html:
                logger.warning("一覧ページ取得失敗: %s", target_url)
                continue

            soup = BeautifulSoup(html, "lxml")
            found = self._extract_links(soup, target_url)
            logger.debug("[karatsu_city] %s から %d 件のリンク取得", target_url, len(found))
            urls.extend(found)

        # 重複除去
        seen: set[str] = set()
        result: List[str] = []
        for u in urls:
            clean_u = u.split("?")[0]
            if clean_u not in seen:
                seen.add(clean_u)
                result.append(clean_u)

        return result

    def _extract_links(self, soup: BeautifulSoup, base_url: str) -> List[str]:
        """city.karatsu.lg.jp/page/数字.html 形式の URL を収集する"""
        links: List[str] = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            abs_url = to_absolute(href, base_url)
            if DETAIL_URL_PATTERN.search(abs_url) and is_valid_url(abs_url):
                links.append(abs_url)
        return links

    def parse_detail(self, url: str) -> Optional[SubsidyItem]:
        """詳細ページを解析して SubsidyItem を返す"""
        html = self.fetch_html(url)
        if not html:
            return None

        soup = BeautifulSoup(html, "lxml")
        text = html_to_text(html)

        title = self._extract_title(soup)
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

    def _extract_title(self, soup: BeautifulSoup) -> str:
        for selector in DETAIL_TITLE_SELECTORS:
            el = soup.select_one(selector)
            if el:
                text = el.get_text(strip=True)
                if text and len(text) > 3:
                    return text
        title_tag = soup.find("title")
        if title_tag:
            t = title_tag.get_text(strip=True)
            t = re.sub(r"\s*[|｜/]\s*唐津市.*$", "", t).strip()
            if t:
                return t
        return ""

    def _extract_body_html(self, soup: BeautifulSoup) -> str:
        for selector in DETAIL_BODY_SELECTORS:
            el = soup.select_one(selector)
            if el:
                return str(el)
        return str(soup.body) if soup.body else ""

    def _extract_date(self, soup: BeautifulSoup, full_text: str) -> str:
        for selector in DETAIL_DATE_SELECTORS:
            el = soup.select_one(selector)
            if el:
                raw = el.get("datetime", "") or el.get_text(strip=True)
                normalized = normalize_date(raw)
                if normalized:
                    return normalized
        # フォールバック: "YYYY年M月D日更新" パターン
        m = re.search(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日", full_text)
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        return ""
