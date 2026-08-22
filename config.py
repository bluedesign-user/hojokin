"""
設定ファイル
監視対象URL、キーワード、環境変数などをまとめて管理する
"""
import os
from dataclasses import dataclass, field
from typing import List
from dotenv import load_dotenv

load_dotenv()


# ---------------------------------------------------------------------------
# 環境変数
# ---------------------------------------------------------------------------
CHATWORK_API_TOKEN: str = os.environ.get("CHATWORK_API_TOKEN", "")
CHATWORK_ROOM_ID: str = os.environ.get("CHATWORK_ROOM_ID", "")

# DB ファイルパス（GitHub Actions では /tmp に置くと楽）
DB_PATH: str = os.environ.get("DB_PATH", "data/hojokin.db")

# ログレベル
LOG_LEVEL: str = os.environ.get("LOG_LEVEL", "INFO")

# シード実行: 通知せず「送信済み」として DB に記録するだけ。
# DB を失った状態からの復旧時に、過去分が一斉投稿されるのを防ぐために使う。
SEED_ONLY: bool = os.environ.get("SEED_ONLY", "").lower() in ("1", "true", "yes")

# 1回の実行で通知する上限。これを超えたら通知を止めて警告だけ出す。
# DB が消えると全件が「新着」になり、部屋が数十〜百件で埋まる事故になるための安全弁。
# 平常運転では 1 日数件なので 10 で十分。0 を指定すると無制限。
MAX_NOTIFY_PER_RUN: int = int(os.environ.get("MAX_NOTIFY_PER_RUN", "10"))


# ---------------------------------------------------------------------------
# HTTP クライアント共通設定
# ---------------------------------------------------------------------------
REQUEST_TIMEOUT: int = 30          # 秒
REQUEST_DELAY: float = 1.5         # リクエスト間のウェイト（秒）
MAX_RETRIES: int = 3
RETRY_WAIT_MIN: int = 2
RETRY_WAIT_MAX: int = 10

USER_AGENT: str = (
    "Mozilla/5.0 (compatible; SagaSubsidyBot/1.0; "
    "+https://github.com/your-org/hojokin)"
)

HEADERS: dict = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "ja,en;q=0.9",
}


# ---------------------------------------------------------------------------
# 監視対象サイト定義
# ---------------------------------------------------------------------------
@dataclass
class SiteConfig:
    name: str           # サイト表示名
    list_url: str       # 一覧ページ URL
    source_label: str   # 通知に使うラベル
    priority: int       # 1が最高
    enabled: bool = True


SITES: List[SiteConfig] = [
    # ── 第1優先：佐賀県産業イノベーションセンター ─────────────────────────
    SiteConfig(
        name="sagaperch_subsidy_news",
        list_url="https://sagaperch.jp/news/subsidy.php",
        source_label="佐賀県産業イノベーションセンター",
        priority=1,
    ),
    SiteConfig(
        name="sagaperch_support",
        list_url="https://sagaperch.jp/support/purpose-subsidy.php",
        source_label="佐賀県産業イノベーションセンター",
        priority=1,
    ),
    # ── 第2優先：佐賀県公式 ───────────────────────────────────────────────
    SiteConfig(
        name="saga_pref_list",
        list_url="https://www.pref.saga.lg.jp/list00616.html",
        source_label="佐賀県公式",
        priority=2,
    ),
    SiteConfig(
        name="saga_pref_top",
        list_url="https://www.pref.saga.lg.jp/",
        source_label="佐賀県公式",
        priority=2,
    ),
    # ── 第3優先：Jグランツ ───────────────────────────────────────────────
    SiteConfig(
        name="jgrants",
        list_url="https://jgrants-portal.go.jp/subsidy/searchSubsidy?target_area_search=13&keyword=%E4%BD%90%E8%B3%80",
        source_label="Jグランツ",
        priority=3,
    ),
]


# ---------------------------------------------------------------------------
# フィルタリング用キーワード
# ---------------------------------------------------------------------------

# タイトル・本文に含まれると補助金関連と判定するキーワード
SUBSIDY_KEYWORDS: List[str] = [
    "補助金", "助成金", "支援金", "給付金",
    "公募", "募集", "申請受付", "補助事業",
    "交付", "助成", "支援制度",
    "介護", "看護", "医療", "福祉", "障害福祉", "保育", "ケア", "訪問介護", "看護師",
]

# 採択・締切済みとして除外するキーワード（タイトルベース）
EXCLUDE_KEYWORDS: List[str] = [
    "採択結果", "採択者", "採択一覧",
    "終了しました", "受付終了", "募集終了",
    "注意喚起", "お知らせのみ",
    # 交付・選定が済んだ後の事務連絡。募集ではないので通知しない（2026-08-22 追加）
    # 例:「【交付決定】令和8年度…新技術・新製品開発等補助金(二次) 交付決定について」が
    #    「採択結果」を含まないためにすり抜けていた
    "交付決定", "選定結果", "審査結果",
]

# 佐賀県向けと判定するキーワード
SAGA_KEYWORDS: List[str] = [
    "佐賀県", "佐賀", "sagaperch", "sagaperch.jp",
    "pref.saga.lg.jp",
    "唐津", "karatsu",
]

# 概要の最大文字数
SUMMARY_MAX_LENGTH: int = 100

# 初回実行時・DB リセット後に遡って取得する日数（それ以前の情報は通知しない）
LOOKBACK_DAYS: int = int(os.environ.get("LOOKBACK_DAYS", "60"))


# ---------------------------------------------------------------------------
# Chatwork 通知テンプレート
# ---------------------------------------------------------------------------
CHATWORK_MESSAGE_TEMPLATE: str = """\
[info][title]【佐賀県向け補助金・助成金 新着】[/title]\
補助金名：{title}
公開元：{source}
公開日：{published_at}
申請期限：{deadline}
対象：{target_summary}
詳細URL：{url}
概要：{summary}

※要件・対象・締切は必ず公式ページをご確認ください。[/info]"""
