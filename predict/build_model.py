#!/usr/bin/env python3
"""Rail-temperature prediction for sensor TS-1142-S3 (track section TS-1142).

Pipeline
  1. Build 24 months of daily history (SYNTHETIC, seeded, so identical every run).
  2. Train a ridge regression: daily peak rail temp from air Tmax, solar index, wind and
     the previous day's peak (heat soak). No day-of-year feature, so a heatwave outside
     the usual season is not out of distribution.
  3. Evaluate on a time-based hold-out (never shuffled).
  4. Apply the model to the next-30-day weather forecast and report, per day, the
     predicted peak and the probability of exceeding the 48 C stress-free limit.

IMPORTANT: history and the weather forecast are generated demo data, not a Met Office feed.
Replace weather/forecast-next30d.csv with a real feed for production use. Because the history
is synthetic, the hold-out score shows the pipeline works, not that it predicts real rail.

Usage: python3 predict/build_model.py [--as-of 2026-12-08T12:00:00Z] [--limit 48]
Normally run by alert_to_prediction.py, which reads the limit from the asset in Maximo.
"""
import argparse
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error

LIMIT_C = 48.0              # stress-free limit used in ux/01-maximo-detect.html
SPLIT = "2026-06-01"        # train before, hold out from (covers the 2026 summer)
FEATURES = ["air_tmax", "solar", "wind", "prev_peak"]
OUT = Path(__file__).parent / "out"


def make_history(seed=2026):
    rng = np.random.RandomState(seed)
    days = pd.date_range("2024-12-01", "2026-12-08", freq="D")
    n = len(days)
    season = np.sin(2 * np.pi * (days.dayofyear.values - 105) / 365.25)
    air = 14 + 8 * season + rng.normal(0, 2.5, n)
    solar = np.clip(0.40 + 0.40 * season + rng.normal(0, 0.12, n), 0.10, 1.0)
    wind = np.clip(rng.gamma(2.0, 1.6, n), 0.0, 14.0)
    for year in (2025, 2026):                               # heatwave episodes, Jun-Aug
        for _ in range(3):
            start = date(year, 6, 15) + timedelta(days=int(rng.randint(0, 65)))
            length = int(rng.randint(3, 7))
            boost = 9 + rng.rand() * 4
            for k in range(length):
                idx = days.get_indexer([pd.Timestamp(start + timedelta(days=k))])[0]
                if 0 <= idx < n:
                    ramp = math.sin(math.pi * (k + 0.5) / length)
                    air[idx] += boost * ramp
                    solar[idx] = min(1.0, solar[idx] + 0.20 * ramp)
                    wind[idx] = max(0.0, wind[idx] - 2.0 * ramp)
    peak = np.zeros(n)
    base = air + 13 * solar - 0.25 * wind + 3.0             # +3 C: south-facing cutting
    peak[0] = base[0]
    for i in range(1, n):
        peak[i] = base[i] + 0.25 * (peak[i - 1] - base[i - 1]) + rng.normal(0, 1.4)
    df = pd.DataFrame({"date": days, "air_tmax": air, "solar": solar, "wind": wind, "rail_peak": peak})
    df["prev_peak"] = df["rail_peak"].shift(1)
    return df.dropna().reset_index(drop=True)


def make_forecast(as_of, last_peak, peak_day_offset=2):
    """Next-30-day weather SCENARIO: heatwave peaking on Thursday plus a smaller later spell."""
    days = pd.date_range(as_of.date() + timedelta(days=1), periods=30, freq="D")
    d = np.arange(30)
    heat = 13.5 * np.exp(-(((d + 1) - peak_day_offset) / 3.5) ** 2)
    second = 6.0 * np.exp(-((d - 21) / 2.5) ** 2)
    air = 21.0 + heat + second
    solar = np.clip(0.55 + 0.40 * heat / 13.5 + 0.10 * second / 6.0, 0.1, 1.0)
    wind = np.clip(5.5 - 2.5 * heat / 13.5, 0.5, 14.0)
    return pd.DataFrame({"date": days, "air_tmax": air, "solar": solar, "wind": wind})


def phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def main():
    global LIMIT_C
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default="2026-12-08T12:00:00Z")
    ap.add_argument("--limit", type=float, default=LIMIT_C, help="stress-free limit in C (read from the asset's RRMAXTEMP)")
    args = ap.parse_args()
    LIMIT_C = args.limit
    as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
    OUT.mkdir(exist_ok=True)

    hist = make_history()
    train, hold = hist[hist["date"] < SPLIT], hist[hist["date"] >= SPLIT]
    model = Ridge(alpha=1.0).fit(train[FEATURES], train["rail_peak"])

    pred = model.predict(hold[FEATURES])
    resid = hold["rail_peak"].values - pred
    sigma = float(resid.std(ddof=1))
    actual_b, pred_b = hold["rail_peak"].values > LIMIT_C, pred > LIMIT_C
    tp = int((actual_b & pred_b).sum())
    metrics = {
        "train_days": int(len(train)), "holdout_days": int(len(hold)), "split": SPLIT,
        "mae_c": round(float(mean_absolute_error(hold["rail_peak"], pred)), 2),
        "rmse_c": round(float(np.sqrt(mean_squared_error(hold["rail_peak"], pred))), 2),
        "residual_sigma_c": round(sigma, 2),
        "holdout_breach_days_actual": int(actual_b.sum()),
        "holdout_breach_days_predicted": int(pred_b.sum()),
        "holdout_breach_true_positive": tp,
        "coefficients": {f: round(float(c), 3) for f, c in zip(FEATURES, model.coef_)},
        "intercept": round(float(model.intercept_), 2),
    }

    fc = make_forecast(as_of, float(hist["rail_peak"].iloc[-1]))
    prev, peaks = float(hist["rail_peak"].iloc[-1]), []
    for _, r in fc.iterrows():                               # recursive: yesterday's prediction feeds today
        x = pd.DataFrame([[r.air_tmax, r.solar, r.wind, prev]], columns=FEATURES)
        prev = float(model.predict(x)[0])
        peaks.append(prev)
    fc["rail_peak_pred"] = np.round(peaks, 1)
    fc["lo80"] = np.round(fc["rail_peak_pred"] - 1.2816 * sigma, 1)
    fc["hi80"] = np.round(fc["rail_peak_pred"] + 1.2816 * sigma, 1)
    fc["p_exceed_limit"] = [round(1 - phi((LIMIT_C - p) / sigma), 3) for p in fc["rail_peak_pred"]]
    fc["limit_c"] = LIMIT_C
    lo, hi = float(train["air_tmax"].min()), float(train["air_tmax"].max())
    fc["outside_training_range"] = (fc["air_tmax"] < lo) | (fc["air_tmax"] > hi)
    for c in ("air_tmax", "solar", "wind"):
        fc[c] = fc[c].round(2)

    over = fc[fc["rail_peak_pred"] > LIMIT_C]
    peak_row = fc.loc[fc["rail_peak_pred"].idxmax()]
    peak_at = datetime.combine(peak_row["date"].date(), datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=14)
    first = over.iloc[0] if len(over) else None
    summary = {
        "asset": "TS-1142", "sensor": "TS-1142-S3", "site": "WALES", "org": "NWRAIL",
        "as_of": as_of.isoformat(), "limit_c": LIMIT_C,
        "peak_pred_c": float(peak_row["rail_peak_pred"]),
        "peak_date": str(peak_row["date"].date()),
        "peak_p_exceed": float(peak_row["p_exceed_limit"]),
        "hours_to_peak": round((peak_at - as_of).total_seconds() / 3600.0),
        "first_breach_date": str(first["date"].date()) if first is not None else None,
        "days_over_limit_next_30": int(len(over)),
        "days_p_over_50pct": int((fc["p_exceed_limit"] >= 0.5).sum()),
        "days_outside_training_range": int(fc["outside_training_range"].sum()),
        "training_air_tmax_range_c": [round(lo, 1), round(hi, 1)],
        "data_is_synthetic": True,
        "model": metrics,
    }
    hist.round(2).to_csv(OUT / "history-daily.csv", index=False)
    fc.to_csv(OUT / "forecast-next30d.csv", index=False)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "model"}, indent=2, default=str))
    print("model:", json.dumps(metrics))
    print(fc.head(12).to_string(index=False))


if __name__ == "__main__":
    main()
