"""
クローラー基底クラス
HTTPリクエスト・リトライ・パースの共通処理を提供する
"""
import logging
import time
from abc import ABC, abstractmethod
from typing import List, Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config import HEADERS, MAX_RETRIES, REQUEST_DELAY, REQUEST_TIMEOUT, RETRY_WAIT_MAX, RETRY_WAIT_MIN
from storage.db import SubsidyItem
from utils.text import safe_decode

logger = logging.getLogger(__name__)


class BaseCrawler(ABC):
    """全クローラーの基底クラス"""

    source_label: str = "不明"
    list_url: str = ""

    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------

    @retry(
        retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout)),
        stop=stop_after_attempt(MAX_RETRIES),
        wait=wait_exponential(multiplier=1, min=RETRY_WAIT_MIN, max=RETRY_WAIT_MAX),
        reraise=True,
    )
    def _get(self, url: str, **kwargs) -> requests.Response:
        """GET リクエストを送る（タイムアウト・リトライ付き）"""
        logger.debug("GET %s", url)
        resp = self.session.get(url, timeout=REQUEST_TIMEOUT, **kwargs)
        resp.raise_for_status()
        return resp

    def fetch_html(self, url: str) -> Optional[str]:
        """URL を取得して HTML 文字列を返す。失敗時は None。"""
        try:
            resp = self._get(url)
            # Content-Type の charset ヒントを利用
            enc = resp.encoding or "utf-8"
            html = safe_decode(resp.content, hint_encoding=enc)
            time.sleep(REQUEST_DELAY)
            return html
        except requests.HTTPError as e:
            logger.warning("HTTP エラー %s: %s", e.response.status_code, url)
        except Exception as e:
            logger.error("取得失敗 %s: %s", url, e)
        return None

    def parse(self, html: str, base_url: str = "") -> BeautifulSoup:
        return BeautifulSoup(html, "lxml")

    # ------------------------------------------------------------------
    # 抽象メソッド
    # ------------------------------------------------------------------

    @abstractmethod
    def fetch_list(self) -> List[str]:
        """一覧ページから詳細ページ URL を返す"""
        ...

    @abstractmethod
    def parse_detail(self, url: str) -> Optional[SubsidyItem]:
        """詳細ページを解析して SubsidyItem を返す。不要なら None。"""
        ...

    # ------------------------------------------------------------------
    # メインエントリポイント
    # ------------------------------------------------------------------

    def crawl(self) -> List[SubsidyItem]:
        """
        一覧 → 詳細 の順でクロールし SubsidyItem のリストを返す。
        """
        logger.info("[%s] クロール開始: %s", self.source_label, self.list_url)
        detail_urls = self.fetch_list()
        logger.info("[%s] 詳細URL 取得数: %d", self.source_label, len(detail_urls))

        items: List[SubsidyItem] = []
        for url in detail_urls:
            item = self.parse_detail(url)
            if item:
                items.append(item)

        logger.info("[%s] 案件取得数: %d", self.source_label, len(items))
        return items
