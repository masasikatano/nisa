# NISA 成長投資枠・指数プロキシ・バックテスト

2016-09-01（休場なら翌共通営業日）に 240 万円を一括し、NISA 成長投資枠・税ゼロ・分配再投資とみなした **指数プロキシ** の静的バックテストです。実ファンドの基準価額ではありません。仕様は [`spec.md`](spec.md) です。

## 見る

GitHub Pages で `main` ブランチの `/docs` を公開してください（Actions による定期デプロイは使いません）。ローカルでは `docs/` を静的配信します。

```bash
python3 -m http.server -d docs 8000
```

## データを更新する

閲覧時に外部 API は呼びません。更新は手動です。

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/fetch_data.py
```

生成物: `docs/data/meta.json`、`docs/data/series/*.json`、`docs/data/portfolios.json`、`docs/data/fx_scenarios.json`。コミットして Pages に載せます。

## プロキシ（現行）

| スリーブ | 系列 | 信託報酬（税込年率、1/252） |
|----------|------|------------------------------|
| 米 S&P500 相当 | Yahoo `^SP500TR` × `JPY=X` | 0.08140% |
| TOPIX 相当 | Yahoo `1306.T`（NEXT FUNDS TOPIX ETF、調整後終値） | 0.1133% |
| 全世界債券 相当 | Yahoo `BNDX`（USD ヘッジ国際債 ETF）× `JPY=X` | 0.1158% |

TOPIX は公式の配当込み指数そのものではありません。債券は Bloomberg Global Aggregate（米ドルヘッジ）の完全一致ではありません。系列を変えたら `meta.json` と本 README を更新します。補間や黙ったつなぎはしません。

出典は Yahoo Finance。利用条件は Yahoo 側に従います。

## 拡張（2026-09 追加）

- サマリー表に直近期リターン（1年 / 3年 / 5年）を追加。
- 為替シナリオ（`fx_scenarios.json` + ページの表）: 現在購入した前提で、資産価格は現水準維持・為替のみ変動とした5年後の評価額を、ドル円 120〜180 円の終端レート別に試算。感応度分析であり将来予測ではない。将来レート・年率成長は `scripts/fetch_data.py` の定数（`FX_SCENARIO_RATES` など）で変更する。

## 免責

本ページは指数を用いた仮想バックテストであり、実ファンドの基準価額・分配実績ではない。記載のファンド名は「相当する指数＋概算信託報酬」の意味である。投資助言、推奨配分、将来リターンの保証ではない。NISA の制度・枠・課税は簡略化している。
