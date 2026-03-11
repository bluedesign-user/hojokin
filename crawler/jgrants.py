"""
Jグランツ (jgrants-portal.go.jp) クローラー

役割: 補完的な情報源として使用する。
通知本文には可能な限り公募元の公式詳細ページ URL を載せる。
Jグランツの検索結果URLではなく、公募元URLを優先する。

セレクタ設定はこのファイル内で管理する。
"""
import logging
import re
from typing import List, Optional
from urllib.parse import urlencode, urljoin

from bs4 import BeautifulSoup

from crawler.base import BaseCrawler
from storage.db import SubsidyItem
from utils.dates import extract_deadline, normalize_date
from utils.text import clean_title, extract_target_summary, html_to_text, make_summary
from utils.url import is_valid_url, to_absolute

logger = logging.getLogger(__name__)

# ── セレクタ設定 ──────────────────────────────────────────────────────────────
BASE_URL = "https://jgrants-portal.go.jp"

# 佐賀県向け補助金の検索パラメータ
# target_area_search=41 = 佐賀県コード（都道府県番号）
SEARCH_PARAMS = {
    "keyword": "佐賀",
    "target_area_search": "41",  # 佐賀県
    "status": "1",               # 公募中
}
SEARCH_URL = f"{BASE_URL}/subsidy/searchSubsidy?" + urlencode(SEARCH_PARAMS)

# 一覧リンクセレクタ
LIST_LINK_SELECTORS = [
    "a.subsidy-list-item",
    "div.subsidy-item a",
    "ul.subsidy-list li a",
    "div.search-result a",
    "main a",
]

# 詳細ページセレクタ
DETAIL_TITLE_SELECTORS = [
    "h1.subsidy-title",
    "h1.detail-title",
    "div.detail-header h1",
    "main h1",
    "h1",
]

DETAIL_BODY_SELECTORS = [
    "div.subsidy-detail",
    "div.detail-body",
    "main section",
    "main",
]

# 公募元URL セレクタ（Jグランツは公募元リンクを掲載している場合がある）
OFFICIAL_URL_SELECTORS = [
    "a[href*='pref.saga']",
    "a[href*='sagaperch']",
    "div.external-link a",
    "p.official-url a",
]


# ── クローラー実装 ─────────────────────────────────────────────────────────────

class JgrantsCrawler(BaseCrawler):
    """Jグランツ補完クローラー"""

    source_label = "Jグランツ"
    list_url = SEARCH_URL

    def fetch_list(self) -> List[str]:
        """検索結果から補助金詳細ページ URL を収集する"""
        html = self.fetch_html(SEARCH_URL)
        if not html:
            logger.warning("Jグランツ検索結果取得失敗: %s", SEARCH_URL)
            return []

        soup = BeautifulSoup(html, "lxml")
        links: List[str] = []

        for selector in LIST_LINK_SELECTORS:
            elements = soup.select(selector)
            if elements:
                for el in elements:
                    href = el.get("href", "")
                    if not href:
                        continue
                    abs_url = to_absolute(href, BASE_URL)
                    if "jgrants-portal.go.jp" in abs_url and is_valid_url(abs_url):
                        links.append(abs_url)
                if links:
                    break

        # セレクタで取れなければ全リンクから jgrants の個別ページを探す
        if not links:
            for a in soup.find_all("a", href=True):
                href = a["href"]
                abs_url = to_absolute(href, BASE_URL)
                if "jgrants-portal.go.jp/subsidy/" in abs_url and is_valid_url(abs_url):
                    links.append(abs_url)

        # 重複除去
        seen: set[str] = set()
        result = []
        for u in links:
            if u not in seen and u != SEARCH_URL:
                seen.add(u)
                result.append(u)

        logger.debug("[jgrants] %d 件の詳細URL取得", len(result))
        return result

    def parse_detail(self, url: str) -> Optional[SubsidyItem]:
        """Jグランツ詳細ページを解析して SubsidyItem を返す"""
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

        # 公募元の公式URL を優先して取得
        official_url = self._extract_official_url(soup, url)

        published_at = self._extract_date(soup, text)
        deadline = extract_deadline(body_text)
        target_summary = extract_target_summary(body_text)
        summary = make_summary(body_text)

        return SubsidyItem(
            title=clean_title(title),
            url=official_url,  # 公募元URLを優先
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
            t = re.sub(r"\s*[|\-｜]\s*Jグランツ.*$", "", t)
            return t.strip()
        return ""

    def _extract_body_html(self, soup: BeautifulSoup) -> str:
        for selector in DETAIL_BODY_SELECTORS:
            el = soup.select_one(selector)
            if el:
                return str(el)
        return str(soup.body) if soup.body else ""

    def _extract_official_url(self, soup: BeautifulSoup, fallback_url: str) -> str:
        """公募元（佐賀県公式/sagaperch等）のURLを探す。なければ Jグランツ詳細URL を返す。"""
        for selector in OFFICIAL_URL_SELECTORS:
            el = soup.select_one(selector)
            if el:
                href = el.get("href", "")
                if href and is_valid_url(href):
                    return href

        # 本文テキストから公式URLっぽいものを探す
        text = html_to_text(str(soup))
        official_patterns = [
            r"https?://(?:www\.)?pref\.saga\.lg\.jp/[^\s\"'<>]+",
            r"https?://sagaperch\.jp/[^\s\"'<>]+",
        ]
        for pat in official_patterns:
            m = re.search(pat, text)
            if m:
                return m.group(0)

        return fallback_url

    def _extract_date(self, soup: BeautifulSoup, full_text: str) -> str:
        time_el = soup.find("time")
        if time_el:
            raw = time_el.get("datetime", "") or time_el.get_text(strip=True)
            normalized = normalize_date(raw)
            if normalized:
                return normalized
        m = re.search(r"(\d{4})[年/-](\d{1,2})[月/-](\d{1,2})[日]?", full_text)
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        return ""
