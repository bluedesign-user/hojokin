"""
佐賀県産業イノベーションセンター (sagaperch.jp) クローラー

監視対象:
  - 補助金ニュース一覧: https://sagaperch.jp/news/subsidy.php
  - 補助金活用ページ:   https://sagaperch.jp/support/purpose-subsidy.php

セレクタ設定はこのファイル内で管理する。
サイト構造が変わった場合はここを修正する。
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
LIST_URL = "https://sagaperch.jp/news/subsidy.php"
SUPPORT_URL = "https://sagaperch.jp/support/purpose-subsidy.php"
BASE_URL = "https://sagaperch.jp"

# 一覧ページのリンクセレクタ（サイト構造変更時に変更する）
LIST_LINK_SELECTORS = [
    "div.newsList a",       # ニュース一覧の一般的な構造
    "ul.newsList li a",
    "table.list a",
    "div.list a",
    "main a",               # フォールバック
    "article a",
    "#content a",
]

# 詳細ページのタイトルセレクタ
DETAIL_TITLE_SELECTORS = [
    "h1.newsTitle",
    "h1.title",
    "div.newsDetail h1",
    "article h1",
    "h1",
]

# 詳細ページの本文セレクタ
DETAIL_BODY_SELECTORS = [
    "div.newsDetail",
    "div.newsBody",
    "article.news",
    "div.content",
    "main",
    "#content",
]

# 詳細ページの公開日セレクタ
DETAIL_DATE_SELECTORS = [
    "span.date",
    "p.date",
    "div.date",
    "time",
    "span.newsDate",
]


# ── クローラー実装 ─────────────────────────────────────────────────────────────

class SagaperchCrawler(BaseCrawler):
    """佐賀県産業イノベーションセンター補助金ニュース一覧クローラー"""

    source_label = "佐賀県産業イノベーションセンター"
    list_url = LIST_URL

    def fetch_list(self) -> List[str]:
        """補助金ニュース一覧から詳細ページ URL を収集する"""
        urls: List[str] = []

        for target_url in [LIST_URL, SUPPORT_URL]:
            html = self.fetch_html(target_url)
            if not html:
                logger.warning("一覧ページ取得失敗: %s", target_url)
                continue

            soup = BeautifulSoup(html, "lxml")
            found = self._extract_links(soup, target_url)
            logger.debug("[sagaperch] %s から %d 件のリンクを取得", target_url, len(found))
            urls.extend(found)

        # 重複除去・同一ページ除去
        seen: set[str] = set()
        result: List[str] = []
        for u in urls:
            if u not in seen and u not in (LIST_URL, SUPPORT_URL):
                seen.add(u)
                result.append(u)

        return result

    def _extract_links(self, soup: BeautifulSoup, base_url: str) -> List[str]:
        """セレクタを順番に試して a タグの href を収集する"""
        links: List[str] = []

        for selector in LIST_LINK_SELECTORS:
            elements = soup.select(selector)
            if elements:
                for el in elements:
                    href = el.get("href", "")
                    if not href:
                        continue
                    abs_url = to_absolute(href, base_url)
                    # sagaperch.jp のページのみ対象
                    if "sagaperch.jp" in abs_url and is_valid_url(abs_url):
                        links.append(abs_url)
                if links:
                    break

        # セレクタで取れなければ全 <a> から sagaperch.jp リンクを探す
        if not links:
            for a in soup.find_all("a", href=True):
                href = a["href"]
                abs_url = to_absolute(href, base_url)
                if "sagaperch.jp/news/" in abs_url or "sagaperch.jp/support/" in abs_url:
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

        # タイトル取得
        title = self._extract_title(soup)
        if not title:
            logger.debug("タイトル取得失敗: %s", url)
            return None

        # 本文取得
        body_html = self._extract_body_html(soup)
        body_text = html_to_text(body_html) if body_html else text

        # 公開日
        published_at = self._extract_date(soup, text)

        # 締切日
        deadline = extract_deadline(body_text)

        # 対象者
        target_summary = extract_target_summary(body_text)

        # 概要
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
        # フォールバック: <title> タグ
        title_tag = soup.find("title")
        if title_tag:
            t = title_tag.get_text(strip=True)
            # サイト名を除去
            t = re.sub(r"\s*[|\-｜]\s*佐賀県産業イノベーションセンター.*$", "", t)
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
        # フォールバック: テキストから日付を探す
        m = re.search(r"(\d{4})[年/-](\d{1,2})[月/-](\d{1,2})[日]?", full_text)
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        return ""
