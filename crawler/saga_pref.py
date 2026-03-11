"""
佐賀県公式サイト (pref.saga.lg.jp) クローラー

監視対象:
  - 事業者支援一覧: https://www.pref.saga.lg.jp/list00616.html
  - トップページ:   https://www.pref.saga.lg.jp/

セレクタ設定はこのファイル内で管理する。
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

# ── セレクタ設定 ──────────────────────────────────────────────────────────────
LIST_URL = "https://www.pref.saga.lg.jp/list00616.html"
TOP_URL = "https://www.pref.saga.lg.jp/"
BASE_URL = "https://www.pref.saga.lg.jp"

# 一覧ページのリンクセレクタ
LIST_LINK_SELECTORS = [
    "ul.listLink li a",
    "div.kiji-list a",
    "table.listTable a",
    "ul.newsList li a",
    "#main-content a",
    "main a",
    "#content a",
]

# 補助金関連ページかどうかの URL パターン（佐賀県公式の kiji ページ）
DETAIL_URL_PATTERN = re.compile(r"pref\.saga\.lg\.jp/kiji\d+")

# 詳細ページのタイトルセレクタ
DETAIL_TITLE_SELECTORS = [
    "h1.kijiTitle",
    "h2.kiji-title",
    "div.kiji-content h1",
    "#main-content h1",
    "main h1",
    "h1",
]

# 詳細ページの本文セレクタ
DETAIL_BODY_SELECTORS = [
    "div.kiji-content",
    "div#kiji-content",
    "div.kiji-body",
    "#main-content",
    "main",
]

# 日付セレクタ
DETAIL_DATE_SELECTORS = [
    "p.kiji-date",
    "span.date",
    "div.kiji-meta time",
    "time",
]


# ── クローラー実装 ─────────────────────────────────────────────────────────────

class SagaPrefCrawler(BaseCrawler):
    """佐賀県公式サイトの事業者支援情報クローラー"""

    source_label = "佐賀県公式"
    list_url = LIST_URL

    def fetch_list(self) -> List[str]:
        """一覧ページ・トップページから詳細ページ URL を収集する"""
        urls: List[str] = []

        for target_url in [LIST_URL, TOP_URL]:
            html = self.fetch_html(target_url)
            if not html:
                logger.warning("一覧ページ取得失敗: %s", target_url)
                continue

            soup = BeautifulSoup(html, "lxml")
            found = self._extract_links(soup, target_url)
            logger.debug("[saga_pref] %s から %d 件のリンク取得", target_url, len(found))
            urls.extend(found)

        # 重複除去
        seen: set[str] = set()
        result: List[str] = []
        for u in urls:
            if u not in seen:
                seen.add(u)
                result.append(u)

        return result

    def _extract_links(self, soup: BeautifulSoup, base_url: str) -> List[str]:
        """セレクタを試してリンクを収集する"""
        links: List[str] = []

        for selector in LIST_LINK_SELECTORS:
            elements = soup.select(selector)
            if elements:
                for el in elements:
                    href = el.get("href", "")
                    if not href:
                        continue
                    abs_url = to_absolute(href, base_url)
                    if "pref.saga.lg.jp" in abs_url and is_valid_url(abs_url):
                        links.append(abs_url)
                if links:
                    break

        # セレクタで取れなければ全 <a> から kiji ページリンクを探す
        if not links:
            for a in soup.find_all("a", href=True):
                href = a["href"]
                abs_url = to_absolute(href, base_url)
                if "pref.saga.lg.jp" in abs_url and is_valid_url(abs_url):
                    links.append(abs_url)

        # kiji ページ（個別案件）だけに絞る
        links = [u for u in links if "kiji" in u or "list" in u]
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
            if el and el.get_text(strip=True):
                return el.get_text(strip=True)
        title_tag = soup.find("title")
        if title_tag:
            t = title_tag.get_text(strip=True)
            t = re.sub(r"\s*[|\-｜]\s*佐賀県.*$", "", t)
            return t.strip()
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
        m = re.search(r"(\d{4})[年/-](\d{1,2})[月/-](\d{1,2})[日]?", full_text)
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        return ""
