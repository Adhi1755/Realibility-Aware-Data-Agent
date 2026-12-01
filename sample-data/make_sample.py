"""Generates sample-data/marketing_sales.xlsx (+ .csv): 240 weekly store records with realistic quirks.

Run from the repo root:  .venv/bin/python sample-data/make_sample.py
Planted structure (so results are checkable):
  sales ~ 120 + 3.1*advertising_spend - 4.0*price + 0.6*store_size + 8*promo_running + regional offset + noise
  foot_traffic is correlated with advertising_spend (a plausible covariate); a few sales outliers and ~4% missing foot_traffic.
"""

from pathlib import Path

import numpy as np
import pandas as pd

rng = np.random.default_rng(2026)
n = 240
region = rng.choice(["North", "South", "East", "West"], n, p=[0.3, 0.25, 0.25, 0.2])
advertising = rng.gamma(shape=6, scale=4.5, size=n).round(2)  # thousands of dollars
price = rng.normal(24, 3.5, n).round(2)
store_size = rng.integers(80, 320, n)
promo = rng.random(n) < 0.35
foot_traffic = (400 + 18 * advertising + 1.4 * store_size + rng.normal(0, 90, n)).round(0)
offset = pd.Series(region).map({"North": 0, "South": 12, "East": -6, "West": 5}).to_numpy()
sales = 120 + 3.1 * advertising - 4.0 * price + 0.6 * store_size + 8 * promo + offset + rng.normal(0, 22, n)
sales[[7, 91, 168]] += [420, -260, 380]  # outliers
sales = sales.round(2)
foot_traffic = pd.Series(foot_traffic)
foot_traffic[rng.choice(n, 10, replace=False)] = np.nan

df = pd.DataFrame(
    {
        "week": pd.date_range("2024-01-07", periods=n, freq="W").date,
        "region": region,
        "advertising_spend": advertising,
        "price": price,
        "store_size": store_size,
        "foot_traffic": foot_traffic,
        "promo_running": np.where(promo, "yes", "no"),
        "sales": sales,
    }
)

out = Path(__file__).parent
df.to_excel(out / "marketing_sales.xlsx", index=False)
df.to_csv(out / "marketing_sales.csv", index=False)
print(f"wrote {len(df)} rows x {df.shape[1]} columns to {out}")
