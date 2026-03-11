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
# sagaperch.jp: li > a (class="new" or None) が各ニュース記事へのリンク
# NOTE: class="new" は最新マーク付きのみ。全件取得はフォールバックで対応
LIST_LINK_SELECTORS = [
    "li a",                 # sagaperch.jp 実際の構造（全件）
    "ul#news_list li a",
    "div.newsList a",
    "ul.newsList li a",
    "table.list a",
    "div.list a",
]

# 詳細ページのタイトルセレクタ
# sagaperch.jp 実際の構造: section.detail div.inner h3
DETAIL_TITLE_SELECTORS = [
    "section.detail div.inner h3",   # sagaperch.jp 実際の構造
    "article h3",
    "h1.newsTitle",
    "h1.title",
    "div.newsDetail h1",
]

# 詳細ページの本文セレクタ
# sagaperch.jp: section.detail div.inner div.content
DETAIL_BODY_SELECTORS = [
    "section.detail div.inner div.content",  # sagaperch.jp 実際の構造
    "section.detail",
    "div.newsDetail",
    "div.newsBody",
    "article.news",
    "main",
]

# 詳細ページの公開日セレクタ
# sagaperch.jp: section.detail div.inner div.info (例: "補助金2026.03.09")
DETAIL_DATE_SELECTORS = [
    "section.detail div.inner div.info",  # sagaperch.jp 実際の構造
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

        # 重複除去・クエリパラメータ除去・同一ページ除去
        seen: set[str] = set()
        result: List[str] = []
        for u in urls:
            # クエリパラメータを除去した正規化URL で重複チェック
            clean_u = u.split("?")[0]
            if clean_u not in seen and clean_u not in (LIST_URL, SUPPORT_URL):
                seen.add(clean_u)
                result.append(clean_u)

        return result

    def _extract_links(self, soup: BeautifulSoup, base_url: str) -> List[str]:
        """
        /news/数字.php 形式の URL のみを収集する。
        sagaperch.jp のニュース記事ページはこのパターンで統一されている。
        """
        links: List[str] = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            abs_url = to_absolute(href, base_url)
            # /news/6桁数字.php のみ対象（一覧ページ・ナビゲーションを除外）
            if re.search(r"sagaperch\.jp/news/\d+\.php$", abs_url):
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
            if el:
                text = el.get_text(strip=True)
                # ロゴ要素（h1.logo）や短すぎるものは除外
                if text and len(text) > 5 and "Saga Industrial" not in text:
                    return text
        # フォールバック: <title> タグ（sagaperch.jp は title に記事タイトルが入る）
        title_tag = soup.find("title")
        if title_tag:
            t = title_tag.get_text(strip=True)
            # " | お知らせ | 佐賀県産業イノベーションセンター" などを除去
            t = re.sub(r"\s*[|｜]\s*.+$", "", t)
            t = t.strip()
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
                # sagaperch.jp の div.info は "補助金2026.03.09" 形式
                # YYYY.MM.DD パターンも対応
                dot_m = re.search(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", raw)
                if dot_m:
                    return f"{dot_m.group(1)}-{int(dot_m.group(2)):02d}-{int(dot_m.group(3)):02d}"
                normalized = normalize_date(raw)
                if normalized:
                    return normalized
        # フォールバック: テキストから日付を探す
        m = re.search(r"(\d{4})[年/.\-](\d{1,2})[月/.\-](\d{1,2})[日]?", full_text)
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        return ""
