# Retail Growth & Promotion Intelligence

This project uses grocery sales and promotion data to estimate whether a product display increased total category sales or shifted sales between products and weeks.

## Run the project locally

1. Download `transactions.rds`, `promotions.rds`, and `products.rda` from the [Complete Journey data directory](https://github.com/bradleyboehmke/completejourney/tree/master/data) and save them in `data/raw/`.
2. From the project folder, run the following commands in PowerShell with Python 3.13.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_data.py
.\.venv\Scripts\python.exe build_weekly_sales.py
```

The loader creates `data/retail.duckdb`. The SQL build creates `weekly_sales_promotions` at the store, product, and week grain for weeks with recorded transactions. It checks that the join preserves transaction counts and retailer sales. Missing promotion status is labeled `unknown`, and contradictory source records are labeled `conflicting`.

The first build reconciled **1,469,307 transaction lines**, **1,338,177 weekly rows**, and **$4,596,039.58 in retailer sales**. The next milestone is an estimated sales baseline using comparable stores, followed by a Power BI report and a GenAI brief based on calculated metrics.
