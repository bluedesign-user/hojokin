"""
URL ユーティリティ
- 相対 URL → 絶対 URL 変換
- URL 正規化
"""
from urllib.parse import urljoin, urlparse, urlunparse


def to_absolute(url: str, base_url: str) -> str:
    """相対 URL を絶対 URL に変換する"""
    if not url:
        return ""
    return urljoin(base_url, url)


def normalize_url(url: str) -> str:
    """
    URL を正規化する:
    - フラグメント (#...) を除去
    - 末尾スラッシュを除去
    - 小文字に統一（スキーム・ホストのみ）
    """
    if not url:
        return ""
    parsed = urlparse(url)
    # scheme + netloc を小文字化
    normalized = parsed._replace(
        scheme=parsed.scheme.lower(),
        netloc=parsed.netloc.lower(),
        fragment="",  # フラグメント除去
    )
    result = urlunparse(normalized).rstrip("/")
    return result


def is_valid_url(url: str) -> bool:
    """URL として有効かチェックする"""
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def is_detail_page(url: str, list_url: str) -> bool:
    """
    URL が一覧ページではなく詳細ページと思われるか判定する。
    一覧ページ自体と同一URLは詳細ページでないとみなす。
    """
    if normalize_url(url) == normalize_url(list_url):
        return False
    return is_valid_url(url)
