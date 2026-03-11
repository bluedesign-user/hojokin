"""
日付ユーティリティ
- 様々な日本語・英語日付フォーマットを YYYY-MM-DD に正規化する
"""
import re
from typing import Optional

from dateutil import parser as dateutil_parser


def normalize_date(raw: Optional[str]) -> str:
    """
    日付文字列を YYYY-MM-DD 形式に正規化する。
    パース不可の場合は空文字を返す。
    """
    if not raw:
        return ""

    text = raw.strip()

    # YYYY年MM月DD日 → YYYY-MM-DD
    m = re.search(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日", text)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

    # YYYY/MM/DD or YYYY-MM-DD
    m = re.search(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", text)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

    # 令和対応（簡易）
    reiwa_m = re.search(r"令和\s*(\d+)年\s*(\d{1,2})月\s*(\d{1,2})日", text)
    if reiwa_m:
        year = 2018 + int(reiwa_m.group(1))
        return f"{year}-{int(reiwa_m.group(2)):02d}-{int(reiwa_m.group(3)):02d}"

    # dateutil にフォールバック
    try:
        dt = dateutil_parser.parse(text, fuzzy=True)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return ""


def extract_deadline(text: str) -> str:
    """
    本文テキストから締切日・申請期限を抽出して YYYY-MM-DD に正規化する。
    複数の候補がある場合は最初に見つかったものを返す。
    """
    # 「申請期限」「締切」「〆切」「受付終了」などの後に続く日付を探す
    patterns = [
        r"申請[期間限締切〆]*[：:\s]*(.{0,30})",
        r"締[め切]*(り)?[日期]?[：:\s]*(.{0,30})",
        r"〆切[：:\s]*(.{0,30})",
        r"受付終了[：:\s]*(.{0,30})",
        r"募集期間[：:\s]*(.{0,50})",
        r"公募期間[：:\s]*(.{0,50})",
    ]

    for pat in patterns:
        m = re.search(pat, text)
        if m:
            candidate = m.group(m.lastindex or 1)
            normalized = normalize_date(candidate)
            if normalized:
                return normalized

    return "不明"
