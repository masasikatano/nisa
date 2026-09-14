#!/usr/bin/env python3
"""Fetch proxy series and write static JSON for the NISA backtest site."""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]
DOCS_DATA = ROOT / "docs" / "data"
SERIES_DIR = DOCS_DATA / "series"
RUN_2006_DIR = DOCS_DATA / "run_2006"

START_REQUESTED = date(2016, 9, 1)
START_2006 = date(2006, 9, 1)
END_2006 = date(2016, 8, 31)
INITIAL = 2_400_000.0
BETA_WINDOW = 480  # ~2 years of common JP/US business days

RECENT_YEARS = (1, 3, 5)
FX_HORIZON_YEARS = 5
FX_SCENARIO_RATES = [120.0, 130.0, 140.0, 165.0, 180.0]
SLEEVE_ANNUAL_GROWTH = {
    "us_sp500": 0.0,
    "jp_topix": 0.0,
    "global_bond": 0.0,
}
USD_EXPOSED = {"us_sp500", "global_bond"}

FEE = {
    "us_sp500": 0.000814,
    "jp_topix": 0.001133,
    "global_bond": 0.001158,
}

SCENARIOS = {
    "a_sp500": {
        "id": "a_sp500",
        "name": "A. Slim S&P500 相当 100%",
        "weights": {"us_sp500": 1.0},
    },
    "b_50_50": {
        "id": "b_50_50",
        "name": "B. 50/50",
        "weights": {"us_sp500": 0.5, "jp_topix": 0.5},
    },
    "c_bogle_3": {
        "id": "c_bogle_3",
        "name": "C. 3ファンド（Bogleheads 風）",
        "weights": {"us_sp500": 0.4, "jp_topix": 0.4, "global_bond": 0.2},
    },
}


def _download(ticker: str, start: str, end: str | None = None) -> pd.Series:
    df = yf.download(
        ticker,
        start=start,
        end=end,
        auto_adjust=True,
        progress=False,
        threads=False,
    )
    if df is None or df.empty:
        raise RuntimeError(f"empty download: {ticker}")
    if isinstance(df.columns, pd.MultiIndex):
        close = df["Close"]
        if isinstance(close, pd.DataFrame):
            close = close.iloc[:, 0]
    else:
        close = df["Close"] if "Close" in df.columns else df.iloc[:, 0]
    s = close.astype(float).dropna()
    s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    s.name = ticker
    return s


def _align_common(*series: pd.Series) -> pd.DataFrame:
    df = pd.concat(series, axis=1, sort=True)
    return df.dropna(how="any")


def _net_index(gross: pd.Series, fee_annual: float) -> pd.Series:
    r = gross.pct_change()
    r_net = r - fee_annual / 252.0
    r_net.iloc[0] = 0.0
    idx = (1.0 + r_net).cumprod()
    idx = idx / idx.iloc[0]
    return idx


def _rolling_beta(y: pd.Series, x: pd.Series, window: int) -> pd.Series:
    """OLS beta with intercept, rolling window of daily returns."""
    yr = y.pct_change()
    xr = x.pct_change()
    out = pd.Series(index=y.index, dtype=float)
    n = len(y)
    yv = yr.to_numpy()
    xv = xr.to_numpy()
    for i in range(n):
        if i < window:
            out.iloc[i] = np.nan
            continue
        yy = yv[i - window + 1 : i + 1]
        xx = xv[i - window + 1 : i + 1]
        mask = np.isfinite(yy) & np.isfinite(xx)
        yy = yy[mask]
        xx = xx[mask]
        if len(yy) < window * 0.9:
            out.iloc[i] = np.nan
            continue
        varx = np.var(xx, ddof=1)
        if varx <= 0:
            out.iloc[i] = np.nan
            continue
        # intercept OLS: beta = cov(x,y)/var(x)
        cov = np.cov(xx, yy, ddof=1)[0, 1]
        out.iloc[i] = cov / varx
    return out


def _recent_returns(points: list[dict], years: tuple[int, ...]) -> dict[str, float | None]:
    end_date = datetime.strptime(points[-1]["date"], "%Y-%m-%d").date()
    out: dict[str, float | None] = {}
    for y in years:
        try:
            target = date(end_date.year - y, end_date.month, end_date.day)
        except ValueError:  # Feb 29 anchor
            target = date(end_date.year - y, end_date.month, 28)
        prior = max(
            (p for p in points if p["date"] <= target.isoformat()),
            key=lambda p: p["date"],
            default=None,
        )
        out[f"return{y}y"] = (
            None if prior is None else points[-1]["value"] / prior["value"] - 1.0
        )
    return out


def _drawdown(values: pd.Series) -> pd.Series:
    peak = values.cummax()
    return values / peak - 1.0


def _points(s: pd.Series) -> list[dict]:
    return [
        {"date": idx.strftime("%Y-%m-%d"), "value": float(val)}
        for idx, val in s.items()
        if math.isfinite(float(val))
    ]


BOND_PROXIES = {
    "bndx": {
        "ticker": "BNDX",
        "proxy": "Vanguard Total International Bond ETF (BNDX, USDヘッジ) × USDJPY。Bloomberg Global Aggregate（米ドルヘッジ）の完全一致ではない",
        "sourceUrl": "https://finance.yahoo.com/quote/BNDX",
    },
    "agg": {
        "ticker": "AGG",
        "proxy": "iShares Core U.S. Aggregate Bond ETF (AGG) × USDJPY。米総合債であり全世界・米ドルヘッジではない",
        "sourceUrl": "https://finance.yahoo.com/quote/AGG",
    },
}

JP_PROXIES = {
    "1306": {
        "proxy": "NEXT FUNDS TOPIX ETF (1306.T) 調整後終値（分配再投資近似）。公式 TOPIX 配当込み指数そのものではない",
        "sourceUrl": "https://finance.yahoo.com/quote/1306.T",
    },
    "ewj": {
        "proxy": "iShares MSCI Japan ETF (EWJ) × USDJPY。Yahoo の 1306.T が 2009 以前を欠くため 2006 ランのみ使用。TOPIX そのものではない",
        "sourceUrl": "https://finance.yahoo.com/quote/EWJ",
    },
}


def _sleeve_defs(
    us_gross: pd.Series,
    jp_gross: pd.Series,
    bond_gross: pd.Series,
    bond_key: str,
    jp_key: str = "1306",
) -> dict:
    bond = BOND_PROXIES[bond_key]
    jp = JP_PROXIES[jp_key]
    return {
        "us_sp500": {
            "id": "us_sp500",
            "name": "eMAXIS Slim 米国株式（S&P500）相当",
            "proxy": "S&P 500 Total Return (Yahoo ^SP500TR) × USDJPY (Yahoo JPY=X)、信託報酬控除後",
            "source": "Yahoo Finance",
            "sourceUrl": "https://finance.yahoo.com/quote/%5ESP500TR",
            "feeAnnual": FEE["us_sp500"],
            "net": _net_index(us_gross, FEE["us_sp500"]),
        },
        "jp_topix": {
            "id": "jp_topix",
            "name": "SBI・iシェアーズ・TOPIX 相当",
            "proxy": jp["proxy"],
            "source": "Yahoo Finance",
            "sourceUrl": jp["sourceUrl"],
            "feeAnnual": FEE["jp_topix"],
            "net": _net_index(jp_gross, FEE["jp_topix"]),
        },
        "global_bond": {
            "id": "global_bond",
            "name": "SBI・iシェアーズ・全世界債券 相当",
            "proxy": bond["proxy"],
            "source": "Yahoo Finance",
            "sourceUrl": bond["sourceUrl"],
            "feeAnnual": FEE["global_bond"],
            "net": _net_index(bond_gross, FEE["global_bond"]),
        },
    }


def _write_series(sleeves: dict, series_dir: Path) -> None:
    series_dir.mkdir(parents=True, exist_ok=True)
    for sid, meta in sleeves.items():
        payload = {
            "id": meta["id"],
            "name": meta["name"],
            "proxy": meta["proxy"],
            "source": meta["source"],
            "sourceUrl": meta["sourceUrl"],
            "feeAnnual": meta["feeAnnual"],
            "points": _points(meta["net"]),
        }
        (series_dir / f"{sid}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def _build_portfolios(sleeves: dict, us_gross: pd.Series) -> list[dict]:
    us_gross_idx = us_gross / us_gross.iloc[0]
    portfolios = []
    for sc in SCENARIOS.values():
        sleeve_values = {}
        for sleeve_id, w in sc["weights"].items():
            net = sleeves[sleeve_id]["net"]
            sleeve_values[sleeve_id] = INITIAL * w * (net / net.iloc[0])
        port = sum(sleeve_values.values())
        port.name = "value"
        dd = _drawdown(port)
        beta = _rolling_beta(port, us_gross_idx, BETA_WINDOW)

        points = []
        for ts in port.index:
            weights = {
                k: float(v.loc[ts] / port.loc[ts]) for k, v in sleeve_values.items()
            }
            b = beta.loc[ts]
            points.append(
                {
                    "date": ts.strftime("%Y-%m-%d"),
                    "value": float(port.loc[ts]),
                    "return_since_start": float(port.loc[ts] / INITIAL - 1.0),
                    "drawdown": float(dd.loc[ts]),
                    "beta_2y": None if not math.isfinite(float(b)) else float(b),
                    "weights": weights,
                }
            )

        last = points[-1]
        n_days = len(points) - 1
        cagr = (last["value"] / INITIAL) ** (252.0 / n_days) - 1.0 if n_days > 0 else 0.0
        max_dd = float(dd.min())
        latest_beta = last["beta_2y"]
        recent = _recent_returns(points, RECENT_YEARS)

        portfolios.append(
            {
                "id": sc["id"],
                "name": sc["name"],
                "initialWeights": sc["weights"],
                "summary": {
                    "value": last["value"],
                    "pnl": last["value"] - INITIAL,
                    "returnSinceStart": last["return_since_start"],
                    "cagr": cagr,
                    "maxDrawdown": max_dd,
                    "beta2y": latest_beta,
                    "weights": last["weights"],
                    **recent,
                },
                "points": points,
            }
        )
    return portfolios


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _meta_payload(
    fetched_at: str,
    requested_start: date,
    start,
    end,
    common,
    sleeves: dict,
    extra_notes: list[str],
) -> dict:
    return {
        "fetchedAt": fetched_at,
        "requestedStart": requested_start.isoformat(),
        "startDate": start.strftime("%Y-%m-%d"),
        "endDate": end.strftime("%Y-%m-%d"),
        "initial": INITIAL,
        "businessDays": int(len(common)),
        "betaWindowDays": BETA_WINDOW,
        "cagrNote": "年率 = (終値 / 2,400,000) ^ (252 / 営業日数) - 1。営業日数は開始日を除く共通営業日。",
        "sources": [
            {
                "id": "us_sp500",
                "proxy": sleeves["us_sp500"]["proxy"],
                "source": "Yahoo Finance",
                "url": sleeves["us_sp500"]["sourceUrl"],
            },
            {
                "id": "jp_topix",
                "proxy": sleeves["jp_topix"]["proxy"],
                "source": "Yahoo Finance",
                "url": sleeves["jp_topix"]["sourceUrl"],
            },
            {
                "id": "global_bond",
                "proxy": sleeves["global_bond"]["proxy"],
                "source": "Yahoo Finance",
                "url": sleeves["global_bond"]["sourceUrl"],
            },
        ],
        "proxyNotes": [
            "全期間を実ファンド基準価額ではなく指数／ETF プロキシで通算している。",
            "信託報酬は現行税込年率を 1/252 で日割り控除。実績報酬・隠れコスト・売買コストは含まない。",
            "欠損日は点を置かない。リターンは日米（および債券 ETF）の共通営業日のみ。",
            "1306.T は TOPIX 配当込み指数そのものではない（ETF の分配再投資近似）。",
            *extra_notes,
        ],
        "disclaimer": (
            "本ページは指数を用いた仮想バックテストであり、実ファンドの基準価額・分配実績ではない。"
            "記載のファンド名は「相当する指数＋概算信託報酬」の意味である。"
            "投資助言、推奨配分、将来リターンの保証ではない。"
            "NISA の制度・枠・課税は簡略化している。"
        ),
    }


def _slice_common(us_yen: pd.Series, jp: pd.Series, bond_yen: pd.Series, start_d: date, end_d: date | None):
    common = _align_common(us_yen, jp, bond_yen)
    common = common[common.index.date >= start_d]
    if end_d is not None:
        common = common[common.index.date <= end_d]
    if common.empty:
        raise RuntimeError(f"no common business days in {start_d}..{end_d}")
    start = common.index[0]
    end = common.index[-1]
    return common.loc[start:end], start, end


def main() -> None:
    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    fetch_start = "2006-08-01"

    sp500tr = _download("^SP500TR", fetch_start)
    usdjpy = _download("JPY=X", fetch_start)
    topix_etf = _download("1306.T", fetch_start)
    bndx = _download("BNDX", fetch_start)
    agg = _download("AGG", fetch_start)
    ewj = _download("EWJ", fetch_start)

    us_yen_gross = (sp500tr * usdjpy).dropna()
    us_yen_gross.name = "us_yen_gross"
    bndx_yen = (bndx * usdjpy).dropna()
    bndx_yen.name = "bond_yen_gross"
    agg_yen = (agg * usdjpy).dropna()
    agg_yen.name = "bond_yen_gross"
    topix_etf.name = "jp_topix_gross"
    ewj_yen = (ewj * usdjpy).dropna()
    ewj_yen.name = "jp_topix_gross"

    common_2016, start_2016, end_2016 = _slice_common(
        us_yen_gross, topix_etf, bndx_yen, START_REQUESTED, None
    )
    sleeves_2016 = _sleeve_defs(
        common_2016["us_yen_gross"],
        common_2016["jp_topix_gross"],
        common_2016["bond_yen_gross"],
        "bndx",
    )
    _write_series(sleeves_2016, SERIES_DIR)
    portfolios_2016 = _build_portfolios(sleeves_2016, common_2016["us_yen_gross"])
    _write_json(
        DOCS_DATA / "portfolios.json",
        {
            "initial": INITIAL,
            "startDate": start_2016.strftime("%Y-%m-%d"),
            "endDate": end_2016.strftime("%Y-%m-%d"),
            "scenarios": portfolios_2016,
        },
    )

    common_2006, start_2006, end_2006 = _slice_common(
        us_yen_gross, ewj_yen, agg_yen, START_2006, END_2006
    )
    sleeves_2006 = _sleeve_defs(
        common_2006["us_yen_gross"],
        common_2006["jp_topix_gross"],
        common_2006["bond_yen_gross"],
        "agg",
        jp_key="ewj",
    )
    _write_series(sleeves_2006, RUN_2006_DIR / "series")
    portfolios_2006 = _build_portfolios(sleeves_2006, common_2006["us_yen_gross"])
    _write_json(
        RUN_2006_DIR / "portfolios.json",
        {
            "initial": INITIAL,
            "startDate": start_2006.strftime("%Y-%m-%d"),
            "endDate": end_2006.strftime("%Y-%m-%d"),
            "bondProxy": "AGG",
            "scenarios": portfolios_2006,
        },
    )
    _write_json(
        RUN_2006_DIR / "meta.json",
        _meta_payload(
            fetched_at,
            START_2006,
            start_2006,
            end_2006,
            common_2006,
            sleeves_2006,
            [
                "このランは 2006-09-01〜2016-08-31。債券は AGG（米総合債）、日本株は EWJ（MSCI Japan）。2016 ランとは系列が違う。",
                "Yahoo の 1306.T は 2009 以前が欠けているため、2006 ランでは EWJ × ドル円を使う。",
            ],
        ),
    )

    end = end_2016
    portfolios = portfolios_2016
    start = start_2016
    common = common_2016
    sleeves = sleeves_2016

    fx_now = float(usdjpy.loc[end])
    growth = {
        sid: (1.0 + SLEEVE_ANNUAL_GROWTH[sid]) ** FX_HORIZON_YEARS
        for sid in SLEEVE_ANNUAL_GROWTH
    }
    fx_scenarios = []
    for sc in portfolios:
        value_now = sc["summary"]["value"]
        weights = sc["initialWeights"]
        sleeve_now = {sid: value_now * w for sid, w in weights.items()}
        rates = sorted(set(FX_SCENARIO_RATES) | {round(fx_now, 2)})
        results = []
        for rate in rates:
            future = sum(
                sv * growth[sid] * (rate / fx_now if sid in USD_EXPOSED else 1.0)
                for sid, sv in sleeve_now.items()
            )
            results.append(
                {
                    "fxRate": rate,
                    "isCurrent": rate == round(fx_now, 2),
                    "value": future,
                    "pnl": future - value_now,
                    "return": future / value_now - 1.0,
                }
            )
        fx_scenarios.append(
            {
                "id": sc["id"],
                "name": sc["name"],
                "currentValue": value_now,
                "fxExposure": sum(
                    weights[sid] for sid in weights if sid in USD_EXPOSED
                ),
                "results": results,
            }
        )
    fx_payload = {
        "asOf": end.strftime("%Y-%m-%d"),
        "horizonYears": FX_HORIZON_YEARS,
        "fxNow": fx_now,
        "fxRates": FX_SCENARIO_RATES,
        "sleeveAnnualGrowth": SLEEVE_ANNUAL_GROWTH,
        "usdExposedSleeves": sorted(USD_EXPOSED),
        "notes": [
            "感応度分析であり将来予測ではない。資産価格は現水準維持（年率成長 0%）とし、為替のみ変動させた場合の試算。",
            "為替変動はドル建てスリーブにのみ乗る（乗算: 将来為替 / 現在為替）。円建てスリーブ（TOPIX 相当）は為替の影響を受けない。",
            "将来為替レートや年率成長は scripts/fetch_data.py の定数で変更可能。",
        ],
        "scenarios": fx_scenarios,
    }
    (DOCS_DATA / "fx_scenarios.json").write_text(
        json.dumps(fx_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    _write_json(
        DOCS_DATA / "meta.json",
        _meta_payload(
            fetched_at,
            START_REQUESTED,
            start,
            end,
            common,
            sleeves,
            [
                "BNDX は Bloomberg Global Aggregate（米ドルヘッジ）そのものではない。",
            ],
        ),
    )
    print(
        f"wrote 2016 {start.date()}..{end.date()} days={len(common)}; "
        f"2006 {start_2006.date()}..{end_2006.date()} days={len(common_2006)}"
    )


if __name__ == "__main__":
    main()
