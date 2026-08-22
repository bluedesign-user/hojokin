"""
Chatwork 通知モジュール
- Chatwork API v2 を使って指定ルームにメッセージを投稿する
- APIトークン・ルームIDは環境変数から読み込む
"""
import logging
import time
from typing import Optional

import requests
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config import (
    CHATWORK_API_TOKEN,
    CHATWORK_ROOM_ID,
    CHATWORK_MESSAGE_TEMPLATE,
    MAX_RETRIES,
    RETRY_WAIT_MAX,
    RETRY_WAIT_MIN,
)
from storage.db import SubsidyItem

logger = logging.getLogger(__name__)

CHATWORK_API_BASE = "https://api.chatwork.com/v2"


class ChatworkNotifier:
    """Chatwork 通知クライアント"""

    def __init__(
        self,
        api_token: str = CHATWORK_API_TOKEN,
        room_id: str = CHATWORK_ROOM_ID,
    ) -> None:
        if not api_token:
            raise ValueError("CHATWORK_API_TOKEN が設定されていません")
        if not room_id:
            raise ValueError("CHATWORK_ROOM_ID が設定されていません")

        self.api_token = api_token
        self.room_id = room_id
        self.session = requests.Session()
        self.session.headers.update({"X-ChatWorkToken": self.api_token})

    # ------------------------------------------------------------------
    # メッセージ送信
    # ------------------------------------------------------------------

    @retry(
        retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout)),
        stop=stop_after_attempt(MAX_RETRIES),
        wait=wait_exponential(multiplier=1, min=RETRY_WAIT_MIN, max=RETRY_WAIT_MAX),
        reraise=True,
    )
    def _post_message(self, body: str) -> bool:
        """Chatwork API にメッセージを POST する"""
        url = f"{CHATWORK_API_BASE}/rooms/{self.room_id}/messages"
        resp = self.session.post(
            url,
            data={"body": body, "self_unread": "0"},
            timeout=30,
        )
        if resp.status_code == 200:
            return True
        # レートリミット (429) の場合は少し待つ
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "60"))
            logger.warning("Chatwork レートリミット。%d 秒待機します。", retry_after)
            time.sleep(retry_after)
            raise requests.ConnectionError("rate limited, retry")
        logger.error("Chatwork API エラー: %d %s", resp.status_code, resp.text[:200])
        return False

    def send(self, item: SubsidyItem) -> bool:
        """
        補助金案件を Chatwork に送信する。
        成功: True / 失敗: False
        """
        message = CHATWORK_MESSAGE_TEMPLATE.format(
            title=item.title or "不明",
            source=item.source or "不明",
            published_at=item.published_at or "不明",
            deadline=item.deadline or "不明",
            target_summary=item.target_summary or "不明",
            url=item.url,
            summary=item.summary or "",
        )

        try:
            result = self._post_message(message)
            if result:
                logger.info("Chatwork 送信成功: %s", item.title[:60])
            return result
        except Exception as e:
            logger.error("Chatwork 送信失敗: %s | エラー: %s", item.title[:60], e)
            return False

    def send_summary(self, sent_count: int, skip_count: int, error_count: int) -> None:
        """実行サマリーを Chatwork に送信する（任意）"""
        body = (
            f"[info][title]補助金監視 実行完了[/title]"
            f"新規送信: {sent_count} 件\n"
            f"スキップ: {skip_count} 件\n"
            f"エラー: {error_count} 件[/info]"
        )
        try:
            self._post_message(body)
        except Exception as e:
            logger.warning("サマリー送信失敗: %s", e)

    def notify_suppressed(self, suppressed_count: int, limit: int) -> None:
        """安全弁で通知を抑制したことを1本だけ知らせる。

        DB (送信済み管理) を失うと全件が「新着」扱いになり、部屋が数十〜百件で
        埋まる。その事故を防ぐために通知を止めた、という事実は黙って捨てず伝える。
        """
        body = (
            f"[info][title]⚠️ 補助金監視 通知を抑制しました[/title]"
            f"1回の上限 {limit} 件を超えたため、{suppressed_count} 件の通知を止めました。\n"
            f"送信済みDBが失われた可能性があります。\n\n"
            f"対応: リポジトリ bluedesign-user/hojokin で SEED_ONLY=1 の\n"
            f"シード実行を回して DB を作り直してください "
            f"(通知せず「送信済み」として登録します)。[/info]"
        )
        try:
            self._post_message(body)
        except Exception as e:
            logger.warning("抑制通知の送信失敗: %s", e)
