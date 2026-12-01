# Sample data

* `marketing_sales.xlsx` – dummy dataset for trying RADA (also as `marketing_sales.csv`).
* `make_sample.py` – regenerates both (seeded, deterministic).

Columns: `week` (date) · `region` (North/South/East/West) · `advertising_spend` · `price` · `store_size` · `foot_traffic` (4% missing) ·
`promo_running` (yes/no) · `sales`. Planted structure: advertising ↑ sales (~+3.1 per unit), price ↓ sales (~−4), three extreme `sales` outliers.

Questions to try: *Does advertising spend significantly affect sales?* · *Is sales affected by price?* · *Is advertising spend correlated with sales?*

See `../TESTING.md` for the full walkthrough.
