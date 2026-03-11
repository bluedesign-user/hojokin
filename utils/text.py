"""
テキストユーティリティ
- HTML からプレーンテキストへの変換
- 要約生成
- 文字コード正規化
"""
import re
import unicodedata
from typing import Optional

from bs4 import BeautifulSoup

from config import SUMMARY_MAX_LENGTH


def html_to_text(html: str) -> str:
    """HTML からプレーンテキストを抽出する"""
    soup = BeautifulSoup(html, "lxml")
    # script/style タグを除去
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    return normalize_whitespace(text)


def normalize_whitespace(text: str) -> str:
    """連続する空白・改行を正規化する"""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[ \t\u3000]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def make_summary(text: str, max_length: int = SUMMARY_MAX_LENGTH) -> str:
    """
    テキストから概要を生成する。
    - 補助金説明に見えそうな行を優先的に採用
    - max_length 文字以内に収める
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    # 補助金っぽい文章を優先（動詞・助詞が含まれる行）
    for line in lines:
        if len(line) >= 20 and re.search(r"(支援|補助|助成|募集|対象|事業者|企業|申請)", line):
            return line[:max_length]
    # フォールバック：最初の非空行
    for line in lines:
        if len(line) >= 10:
            return line[:max_length]
    return text[:max_length]


def extract_target_summary(text: str) -> str:
    """
    「対象者」「対象」セクションから対象者情報を抽出する。
    """
    patterns = [
        r"対象者[：:\s]*([^\n]{10,80})",
        r"対象事業者[：:\s]*([^\n]{10,80})",
        r"補助対象[：:\s]*([^\n]{10,80})",
        r"申請できる方[：:\s]*([^\n]{10,80})",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip()
    return "不明"


def clean_title(title: str) -> str:
    """タイトルの余分な空白・記号を除去する"""
    title = normalize_whitespace(title)
    title = re.sub(r"^[\s\-・|｜►▶︎→]+", "", title)
    title = re.sub(r"[\s\-・|｜►▶︎→]+$", "", title)
    return title.strip()


def detect_encoding(raw_bytes: bytes) -> str:
    """
    バイト列から文字コードを推定する（chardet がなくても動く簡易版）。
    """
    # BOM チェック
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw_bytes.startswith(b"\xff\xfe"):
        return "utf-16-le"
    # メタタグから charset を探す
    try:
        snippet = raw_bytes[:2048].decode("ascii", errors="ignore")
        m = re.search(r'charset=["\']?([\w\-]+)', snippet, re.IGNORECASE)
        if m:
            return m.group(1)
    except Exception:
        pass
    # Shift-JIS の特徴的バイトパターン
    try:
        raw_bytes.decode("shift_jis")
        # Shift-JIS 特有バイトが多ければ Shift-JIS と判断
        sjis_count = sum(1 for b in raw_bytes if 0x81 <= b <= 0x9F or 0xE0 <= b <= 0xFC)
        if sjis_count > 10:
            return "shift_jis"
    except UnicodeDecodeError:
        pass
    return "utf-8"


def safe_decode(raw_bytes: bytes, hint_encoding: Optional[str] = None) -> str:
    """
    バイト列を安全に文字列にデコードする。
    """
    encodings = []
    if hint_encoding:
        encodings.append(hint_encoding)
    encodings += [detect_encoding(raw_bytes), "utf-8", "shift_jis", "euc-jp", "latin-1"]

    for enc in encodings:
        try:
            return raw_bytes.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw_bytes.decode("utf-8", errors="replace")
