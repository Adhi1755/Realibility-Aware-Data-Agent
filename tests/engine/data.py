"""SYNTHETIC test fixtures with hand-calculable ground truth. Not user data; never used in the product workflow."""

import numpy as np
import pandas as pd

ROWS = [  # date, channel, revenue, orders, cancelled
    ("2024-01-05", "Email", 100, 2, "no"),
    ("2024-01-20", "Search", 250, 5, "no"),
    ("2024-02-03", "Email", 150, 3, "no"),
    ("2024-02-14", "Social", 80, 1, "yes"),
    ("2024-02-28", "Search", 300, 6, "no"),
    ("2024-03-02", "Social", 120, 2, "no"),
    ("2024-03-15", "Email", 50, 1, "no"),
    ("2024-03-30", "Search", 200, 4, "yes"),
    ("2024-01-25", "Social", 60, 1, "no"),
    ("2024-02-10", "Email", 200, 4, "no"),
    ("2024-03-10", "Social", 90, 2, "no"),
    ("2024-01-12", "Search", 150, 3, "no"),
]
# Hand-calculated truth
TOTAL = 1750
BY_CHANNEL = {"Search": 900, "Email": 500, "Social": 350}
MONTHLY = {"2024-01": 560, "2024-02": 730, "2024-03": 460}
MEDIAN = 135.0
MEAN = 1750 / 12
TOTAL_NOT_CANCELLED = 1470
SEARCH_NOT_CANCELLED = 700


def sales() -> pd.DataFrame:
    return pd.DataFrame(ROWS, columns=["date", "channel", "revenue", "orders", "cancelled"])


def large(n: int = 50_000, seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return pd.DataFrame({
        "date": pd.Timestamp("2023-01-01") + pd.to_timedelta(rng.integers(0, 700, n), unit="D"),
        "channel": rng.choice(["A", "B", "C", "D", "E"], n),
        "revenue": rng.gamma(2.0, 50.0, n).round(2),
        "orders": rng.integers(1, 20, n),
    })
