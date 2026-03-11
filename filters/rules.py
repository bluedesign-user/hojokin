"""
フィルタリングルール
- 補助金関連か判定
- 佐賀県向けか判定
- 採択結果・締切済みを除外
- 重複を排除
"""
import logging
import re
from datetime import date, timedelta
from typing import Optional

from config import EXCLUDE_KEYWORDS, LOOKBACK_DAYS, SAGA_KEYWORDS, SUBSIDY_KEYWORDS

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 内部ヘルパー
# ---------------------------------------------------------------------------

def _contains_any(text: str, keywords: list[str]) -> bool:
    """text に keywords のいずれかが含まれるか（大文字小文字を区別しない）"""
    lower = text.lower()
    return any(kw.lower() in lower for kw in keywords)


def _extract_date_str(text: str) -> Optional[str]:
    """
    テキストから YYYY-MM-DD 形式の日付文字列を抽出する（最初の1件）
    日本語の日付表現 (2026年3月24日) も対応
    """
    # YYYY-MM-DD or YYYY/MM/DD
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    # YYYY年MM月DD日
    m = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", text)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return None


# ---------------------------------------------------------------------------
# 公開 API
# ---------------------------------------------------------------------------

def is_subsidy_related(title: str, body: str = "") -> bool:
    """補助金・助成金関連の情報か判定する"""
    combined = title + " " + body
    result = _contains_any(combined, SUBSIDY_KEYWORDS)
    if not result:
        logger.debug("補助金キーワード不一致: %s", title[:40])
    return result


def is_saga_related(title: str, body: str = "", url: str = "") -> bool:
    """佐賀県向け情報か判定する"""
    combined = title + " " + body + " " + url
    result = _contains_any(combined, SAGA_KEYWORDS)
    if not result:
        logger.debug("佐賀キーワード不一致: %s", title[:40])
    return result


def is_excluded(title: str, body: str = "") -> bool:
    """採択結果・締切済みなど除外対象か判定する"""
    combined = title + " " + body
    if _contains_any(combined, EXCLUDE_KEYWORDS):
        logger.debug("除外キーワード一致: %s", title[:40])
        return True
    return False


def is_deadline_passed(deadline_str: Optional[str]) -> bool:
    """
    deadline_str が過去日付なら True を返す。
    不明・パース不可の場合は安全側（False）を返す。
    """
    if not deadline_str or deadline_str in ("不明", ""):
        return False
    parsed = _extract_date_str(deadline_str)
    if not parsed:
        return False
    try:
        dl = date.fromisoformat(parsed)
        today = date.today()
        if dl < today:
            logger.debug("締切済み: %s (%s)", deadline_str, parsed)
            return True
    except ValueError:
        pass
    return False


def is_too_old(published_at: Optional[str]) -> bool:
    """
    公開日が LOOKBACK_DAYS 日より古い場合 True を返す。
    公開日が不明な場合は安全側（False）を返す。
    """
    if not published_at or published_at == "":
        return False
    parsed = _extract_date_str(published_at)
    if not parsed:
        return False
    try:
        pub = date.fromisoformat(parsed)
        cutoff = date.today() - timedelta(days=LOOKBACK_DAYS)
        if pub < cutoff:
            logger.debug("古すぎる記事: %s (%s, cutoff=%s)", published_at, parsed, cutoff)
            return True
    except ValueError:
        pass
    return False


def should_notify(
    title: str,
    url: str,
    body: str = "",
    deadline: Optional[str] = None,
    published_at: Optional[str] = None,
) -> bool:
    """
    通知すべき案件かどうかを総合判定する。
    True: 通知対象
    False: スキップ
    """
    if is_too_old(published_at):
        logger.info("スキップ（%d日以上前）: %s", LOOKBACK_DAYS, title[:60])
        return False

    if is_excluded(title, body):
        logger.info("スキップ（除外キーワード）: %s", title[:60])
        return False

    if not is_subsidy_related(title, body):
        logger.info("スキップ（補助金関連でない）: %s", title[:60])
        return False

    if not is_saga_related(title, body, url):
        logger.info("スキップ（佐賀向けでない）: %s", title[:60])
        return False

    if is_deadline_passed(deadline):
        logger.info("スキップ（締切済み）: %s", title[:60])
        return False

    return True
