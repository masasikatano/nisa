---
name: nisa-data-update
description: Yahoo Financeから指数プロキシを取得しdocs/data配下を更新する
---

# NISA Data Update

NISA指数プロキシ・バックテストのデータ更新手順。閲覧時に外部APIは呼ばない。更新は手動で行う。

## 実行手順

1. 依存関係を用意する。初回のみ仮想環境を作成する。
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
2. データを取得して静的JSONを再生成する。
   ```bash
   .venv/bin/python scripts/fetch_data.py
   ```
   取得元はYahoo Finance。利用条件はYahoo側に従う。取得ロジック・定数は `scripts/fetch_data.py` のみで変更する。
3. 生成物を確認する。`docs/data/meta.json`、`docs/data/series/*.json`、`docs/data/portfolios.json`、`docs/data/fx_scenarios.json`、および2006ランの `docs/data/run_2006/` が更新される。

## 整合性チェック

更新後、push前に以下を全て確認する。

- `meta.json` と `portfolios.json` の `startDate` / `endDate` が一致すること。既定ランは開始 `2016-09-01`、終了は最新スナップショット日。
- 全3 series（`us_sp500` / `jp_topix` / `global_bond`）の `points` 件数が `meta.businessDays` と一致し、最初と最後の日付が `startDate` / `endDate` と一致すること。
- `fx_scenarios.json` の `asOf` が `meta.endDate` と一致し、`isCurrent: true` の `fxRate` が `fxNow` の丸め値と一致すること。
- 2006ランは期間固定（`2006-09-01`〜`2016-08-31`、日本株 `EWJ`、債券 `AGG`）。`fetchedAt` のみ変わるのが正常。2016ランと並べて優劣を見ない。
- プロキシ系列を変えたら `meta.json` の `proxy` / `proxyNotes` と `README.md` のプロキシ表を更新する。補間や黙ったつなぎはしない。

## 表示確認

- ローカルで静的配信して目視する。
  ```bash
  python3 -m http.server -d docs 8000
  ```
- ページ上部の期間ラン切替（既定 / 2006）が両方表示されること、サマリー表の直近期リターン（1年/3年/5年）と為替シナリオ表が空でないことを確認する。
- 公開は `main` ブランチの `/docs` をGitHub Pagesで配信する。Actionsによる定期デプロイは使わない。

## コミット

生成JSONをコミットしてpushする。`.env` はコミットしない（`.gitignore` 済み）。
