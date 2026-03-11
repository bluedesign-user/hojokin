"""
クローラーパッケージ
各サイト固有のクローラーはこのパッケージ内に配置する。
新しいサイトを追加する場合は:
  1. crawler/<site_name>.py を作成し BaseCrawler を継承する
  2. main.py の CRAWLERS リストに追加する
"""
