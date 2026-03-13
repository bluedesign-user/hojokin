"""
佐賀県向け補助金・助成金監視ツール
実行コマンド: python main.py

処理フロー:
  1. 佐賀県産業イノベーションセンター を巡回（第1優先）
  2. 佐賀県公式サイト を巡回（第2優先）
  3. Jグランツ で補完検索（第3優先）
  4. 唐津市役所 を巡回（第4優先）
  5. 唐津商工会議所 を巡回（第5優先）
  6. フィルタリング → 未送信ならDB保存 → Chatwork通知
"""
import logging
import os
import sys
from typing import List, Tuple

from config import LOG_LEVEL
from crawler.jgrants import JgrantsCrawler
from crawler.karatsu_cci import KaratsuCCICrawler
from crawler.karatsu_city import KaratsuCityCrawler
from crawler.saga_pref import SagaPrefCrawler
from crawler.sagaperch import SagaperchCrawler
from filters.rules import should_notify
from notifier.chatwork import ChatworkNotifier
from storage.db import SubsidyItem, init_db, is_already_sent, mark_as_sent, save_item

# ---------------------------------------------------------------------------
# ロギング設定
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# クローラー定義（優先順に並べる）
# 新しいサイトを追加する場合はここにクローラーを追加する
# ---------------------------------------------------------------------------
CRAWLERS = [
    SagaperchCrawler(),   # 第1優先
    SagaPrefCrawler(),    # 第2優先
    JgrantsCrawler(),     # 第3優先
    KaratsuCityCrawler(), # 第4優先
    KaratsuCCICrawler(),  # 第5優先
]


# ---------------------------------------------------------------------------
# メイン処理
# ---------------------------------------------------------------------------

def process_items(
    items: List[SubsidyItem],
    notifier: ChatworkNotifier,
) -> Tuple[int, int, int]:
    """
    案件リストを処理してChatworkに通知する。

    Returns:
        (sent_count, skip_count, error_count)
    """
    sent_count = 0
    skip_count = 0
    error_count = 0

    for item in items:
        # ── フィルタリング ──────────────────────────────────────────────
        if not should_notify(
            title=item.title,
            url=item.url,
            body=item.summary,
            deadline=item.deadline,
            published_at=item.published_at,
        ):
            skip_count += 1
            continue

        # ── 重複チェック ────────────────────────────────────────────────
        if is_already_sent(item):
            logger.info("スキップ（送信済み）: %s", item.title[:60])
            skip_count += 1
            continue

        # ── DB 保存（sent=False で先に記録してから通知 → 整合性保護） ───
        save_item(item, sent=False)

        # ── Chatwork 通知 ───────────────────────────────────────────────
        success = notifier.send(item)
        if success:
            mark_as_sent(item)
            sent_count += 1
            logger.info("通知完了: %s", item.title[:60])
        else:
            error_count += 1
            logger.error("通知失敗: %s", item.title[:60])

    return sent_count, skip_count, error_count


def main() -> None:
    logger.info("=" * 60)
    logger.info("佐賀県向け補助金・助成金監視ツール 開始")
    logger.info("=" * 60)

    # DB 初期化
    init_db()

    # Chatwork 通知クライアント初期化
    try:
        notifier = ChatworkNotifier()
    except ValueError as e:
        logger.critical("設定エラー: %s", e)
        logger.critical(
            "CHATWORK_API_TOKEN と CHATWORK_ROOM_ID を .env または環境変数に設定してください"
        )
        sys.exit(1)

    total_crawled = 0
    total_sent = 0
    total_skipped = 0
    total_errors = 0

    # ── 各クローラーを順番に実行 ─────────────────────────────────────────
    for crawler in CRAWLERS:
        try:
            items = crawler.crawl()
            total_crawled += len(items)
            sent, skipped, errors = process_items(items, notifier)
            total_sent += sent
            total_skipped += skipped
            total_errors += errors
        except Exception as e:
            logger.error(
                "[%s] クローラーエラー: %s", crawler.source_label, e, exc_info=True
            )
            total_errors += 1

    # ── 実行サマリー ──────────────────────────────────────────────────────
    logger.info("=" * 60)
    logger.info("実行完了サマリー")
    logger.info("  巡回件数  : %d", total_crawled)
    logger.info("  新規通知数: %d", total_sent)
    logger.info("  スキップ数: %d", total_skipped)
    logger.info("  エラー数  : %d", total_errors)
    logger.info("=" * 60)

    # 1件以上通知した場合のみサマリー通知（任意）
    if total_sent > 0:
        notifier.send_summary(total_sent, total_skipped, total_errors)


if __name__ == "__main__":
    main()
