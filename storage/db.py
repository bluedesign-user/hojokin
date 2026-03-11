"""
SQLite 永続化モジュール
- 送信済み案件を管理し重複送信を防ぐ
- URL・タイトル+URL正規化+公開日のハッシュで二重チェック
"""
import hashlib
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Generator, Optional

from config import DB_PATH

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# データクラス
# ---------------------------------------------------------------------------
class SubsidyItem:
    """補助金案件の内部表現"""

    def __init__(
        self,
        title: str,
        url: str,
        source: str,
        published_at: Optional[str] = None,
        deadline: Optional[str] = None,
        target_summary: Optional[str] = None,
        summary: Optional[str] = None,
    ) -> None:
        self.title = title
        self.url = url
        self.source = source
        self.published_at = published_at or ""
        self.deadline = deadline or "不明"
        self.target_summary = target_summary or "不明"
        self.summary = summary or ""
        self.first_seen_at = datetime.now().isoformat()
        self.hash = self._compute_hash()

    def _compute_hash(self) -> str:
        """タイトル + 正規化URL + 公開日でハッシュを生成"""
        normalized_url = self.url.split("?")[0].rstrip("/").lower()
        raw = f"{self.title}|{normalized_url}|{self.published_at}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def __repr__(self) -> str:  # pragma: no cover
        return f"<SubsidyItem title={self.title!r} url={self.url!r}>"


# ---------------------------------------------------------------------------
# DB 管理
# ---------------------------------------------------------------------------
def _ensure_dir(path: str) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)


@contextmanager
def get_connection() -> Generator[sqlite3.Connection, None, None]:
    _ensure_dir(DB_PATH)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """テーブルを初期化（初回起動時に呼ぶ）"""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sent_items (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                title       TEXT    NOT NULL,
                url         TEXT    NOT NULL,
                source      TEXT    NOT NULL,
                published_at TEXT,
                deadline    TEXT,
                target_summary TEXT,
                summary     TEXT,
                first_seen_at TEXT  NOT NULL,
                sent_at     TEXT,
                hash        TEXT    NOT NULL UNIQUE
            );

            CREATE INDEX IF NOT EXISTS idx_url   ON sent_items(url);
            CREATE INDEX IF NOT EXISTS idx_hash  ON sent_items(hash);
            """
        )
    logger.info("DB 初期化完了: %s", DB_PATH)


def is_already_sent(item: SubsidyItem) -> bool:
    """URL またはハッシュが既存なら True を返す"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id FROM sent_items WHERE url = ? OR hash = ? LIMIT 1",
            (item.url, item.hash),
        ).fetchone()
    return row is not None


def save_item(item: SubsidyItem, sent: bool = True) -> None:
    """案件を DB に保存する。sent=True なら sent_at を記録。"""
    now = datetime.now().isoformat()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO sent_items
                (title, url, source, published_at, deadline, target_summary,
                 summary, first_seen_at, sent_at, hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item.title,
                item.url,
                item.source,
                item.published_at,
                item.deadline,
                item.target_summary,
                item.summary,
                item.first_seen_at,
                now if sent else None,
                item.hash,
            ),
        )
    logger.debug("DB 保存: %s", item.title)


def mark_as_sent(item: SubsidyItem) -> None:
    """送信済みとしてマーク（save_item 後に通知が成功した場合に呼ぶ）"""
    now = datetime.now().isoformat()
    with get_connection() as conn:
        conn.execute(
            "UPDATE sent_items SET sent_at = ? WHERE hash = ?",
            (now, item.hash),
        )
    logger.debug("送信済みマーク: %s", item.title)
