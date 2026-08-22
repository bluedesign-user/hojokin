# 佐賀県向け補助金・助成金 監視ツール

佐賀県内企業向けの補助金・助成金情報を公式サイトから自動収集し、Chatwork へ新着通知するツールです。

## 機能

- 佐賀県産業イノベーションセンター・佐賀県公式・Jグランツを定期巡回
- 新着の補助金・助成金情報のみを Chatwork に通知（重複送信なし）
- SQLite で送信済み案件を管理（`data/hojokin.db` をリポジトリにコミットして永続化）
- ローカル実行 / GitHub Actions 両対応
- 1回の実行で通知しすぎない安全弁つき（`MAX_NOTIFY_PER_RUN`、既定 10 件）

---

## セットアップ方法

### 1. リポジトリをクローン

```bash
git clone https://github.com/your-org/hojokin.git
cd hojokin
```

### 2. Python 仮想環境を作成・有効化

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
```

### 3. 依存ライブラリをインストール

```bash
pip install -r requirements.txt
```

### 4. 環境変数を設定

```bash
cp .env.example .env
# .env をエディタで開いて設定を入力する
```

---

## Chatwork API トークン取得方法

1. Chatwork にログインして右上のアイコン →「サービス連携」→「API トークン」を開く
2. 「API トークンを発行する」をクリックしてトークンをコピー
3. `.env` の `CHATWORK_API_TOKEN` に貼り付ける

### ルーム ID の確認方法

通知先のルームを Chatwork で開き、URL を確認します。

```
https://www.chatwork.com/#!rid425550212
                                  ^^^^^^^^^ これがルームID
```

---

## 環境変数設定方法

| 変数名 | 説明 | 必須 |
|--------|------|------|
| `CHATWORK_API_TOKEN` | Chatwork API トークン | ✅ |
| `CHATWORK_ROOM_ID` | 通知先ルーム ID | ✅ |
| `DB_PATH` | SQLite DB ファイルパス（デフォルト: `data/hojokin.db`） | |
| `LOG_LEVEL` | ログレベル（`DEBUG` / `INFO` / `WARNING`）（デフォルト: `INFO`） | |

---

## ローカル実行方法

```bash
# .env を用意した上で実行
python main.py
```

初回実行時は DB が自動作成されます。

---

## GitHub Actions 設定方法

### 1. リポジトリの Secrets に登録

GitHubリポジトリの **Settings → Secrets and variables → Actions** を開き、以下を登録します。

| Secret 名 | 値 |
|-----------|-----|
| `CHATWORK_API_TOKEN` | Chatwork API トークン |
| `CHATWORK_ROOM_ID` | 通知先ルーム ID |

### 2. ワークフローファイルを配置

`.github/workflows/monitor.yml` がリポジトリに含まれています。
**毎日 9:00 と 15:00（JST）** に自動実行されます。

```yaml
# .github/workflows/monitor.yml 参照
```

### 3. 手動実行

GitHub の **Actions タブ** → **「補助金監視」** ワークフロー → **「Run workflow」** で手動実行できます。

---

## よくあるエラー

### `CHATWORK_API_TOKEN が設定されていません`

`.env` ファイルを作成して `CHATWORK_API_TOKEN` と `CHATWORK_ROOM_ID` を設定してください。

### `HTTP エラー 403`

robots.txt や利用規約による制限の可能性があります。`REQUEST_DELAY`（`config.py`）を増やしてアクセス頻度を下げてください。

### `sqlite3.OperationalError: unable to open database`

`DB_PATH` で指定したディレクトリが存在しない場合があります。自動作成されますが、権限エラーの場合は手動で `mkdir -p data` を実行してください。

### `ModuleNotFoundError`

```bash
pip install -r requirements.txt
```
を再実行してください。

---

## 監視対象の追加方法

### 新しいサイトを追加する手順

1. `crawler/` ディレクトリに新しいファイルを作成する（例: `crawler/new_site.py`）
2. `BaseCrawler` を継承して `fetch_list()` と `parse_detail()` を実装する

```python
from crawler.base import BaseCrawler
from storage.db import SubsidyItem

class NewSiteCrawler(BaseCrawler):
    source_label = "新しいサイト名"
    list_url = "https://example.com/list"

    def fetch_list(self):
        html = self.fetch_html(self.list_url)
        # 一覧ページからURLを抽出して返す
        ...

    def parse_detail(self, url):
        html = self.fetch_html(url)
        # 詳細ページをパースして SubsidyItem を返す
        ...
```

3. `main.py` の `CRAWLERS` リストに追加する

```python
from crawler.new_site import NewSiteCrawler

CRAWLERS = [
    SagaperchCrawler(),
    SagaPrefCrawler(),
    JgrantsCrawler(),
    NewSiteCrawler(),   # ← 追加
]
```

---

## ディレクトリ構成

```
hojokin/
├── main.py                  # エントリポイント
├── config.py                # 設定（URL・キーワード・環境変数）
├── requirements.txt
├── .env.example
├── README.md
├── crawler/
│   ├── base.py              # クローラー基底クラス
│   ├── sagaperch.py         # 佐賀県産業イノベーションセンター
│   ├── saga_pref.py         # 佐賀県公式
│   └── jgrants.py           # Jグランツ
├── notifier/
│   └── chatwork.py          # Chatwork 通知
├── storage/
│   └── db.py                # SQLite 永続化
├── filters/
│   └── rules.py             # フィルタリングルール
├── utils/
│   ├── dates.py             # 日付ユーティリティ
│   ├── text.py              # テキストユーティリティ
│   └── url.py               # URL ユーティリティ
├── data/                    # SQLite DB 保存先（自動作成）
└── .github/
    └── workflows/
        └── monitor.yml      # GitHub Actions 定期実行
```

---

## 通知フォーマット例

```
【佐賀県向け補助金・助成金 新着】
補助金名：第6弾 佐賀県中小企業生産性向上支援補助金
公開元：佐賀県産業イノベーションセンター
公開日：2026-03-09
申請期限：2026-04-24
対象：佐賀県内に店舗や事業所を有する中小企業者等
詳細URL：https://www.pref.saga.lg.jp/kiji003118284/index.html
概要：県内事業者の生産性向上の取組を支援する補助金です。

※要件・対象・締切は必ず公式ページをご確認ください。
```

---

## 運用メモ（2026-08-22 改修）

### 2026-06-26 に止まっていた

**public リポジトリのスケジュールワークフローは、リポジトリに 60 日間 活動が無いと
GitHub が自動的に無効化する**（`disabled_inactivity`）。
最終 push 2026-04-27 → その 60 日後の 2026-06-26 が最終実行、で完全に一致した。
誰にもエラーは飛ばず、Chatwork も静かになるだけなので **約2か月 気づかれなかった**。

さらに送信済み管理の SQLite を `actions/cache` に置いていた。
キャッシュは 7 日アクセスが無いと消えるため、既読情報も失われていた。
そのまま再開すると全件が「新着」扱いになり、通知先の部屋が百件超で埋まる状態だった。

### 対策

| # | 対策 | 効果 |
|---|---|---|
| 1 | DB を cache ではなく **リポジトリにコミット** | 既読情報が消えない |
| 2 | 毎回 commit & push する | それ自体が「リポジトリ活動」= 60日ルールで無効化されない |
| 3 | `MAX_NOTIFY_PER_RUN`（既定 10）の安全弁 | DB を失っても部屋が埋まらない。抑制したら1本だけ警告を出す |

### DB を作り直したいとき（シード実行）

通知せず、見つかった案件を「送信済み」として登録するだけのモード。

```bash
# ローカル
SEED_ONLY=1 python main.py

# GitHub 上（Actions → 補助金監視 → Run workflow → seed_only にチェック）
gh workflow run 補助金監視 -R bluedesign-user/hojokin -f seed_only=true
```

### 止まっていないかの監視

Chatwork 側の沈黙は BDG_吉田 Vault の `scripts/zap_silence_monitor.py` が見ている
（`scripts/config/zap_watch_rooms.yaml`）。この仕組みを再開したら、
同ファイルの `ignore` から `rooms` へ戻すこと。
