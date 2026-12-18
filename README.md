# Retail Growth & Promotion Intelligence

This project uses grocery sales and promotion data to estimate whether a product display increased total category sales or shifted sales between products and weeks.

## Dashboard previews

These previews use the project's analyzed promotion data and show the original dashboard layout.

### Promotion Scorecard

![Promotion Scorecard showing 20 analyzed promotions, control stability counts, and event-level lift](docs/images/promotion-scorecard-preview.png)

### Before, During & After

![Before, During and After view comparing actual and expected category sales for one promotion](docs/images/before-during-after-preview.png)

## Run the project locally

1. Download `transactions.rds`, `promotions.rds`, and `products.rda` from the [Complete Journey data directory](https://github.com/bradleyboehmke/completejourney/tree/master/data) and save them in `data/raw/`.
2. From the project folder, run the following commands in PowerShell with Python 3.13.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_data.py
.\.venv\Scripts\python.exe build_weekly_sales.py
.\.venv\Scripts\python.exe analyze_first_promotion.py
.\.venv\Scripts\python.exe analyze_promotion_category.py
```

The loader creates `data/retail.duckdb`. The SQL build creates `weekly_sales_promotions` at the store, product, and week grain for weeks with recorded transactions. It checks that the join preserves transaction counts and retailer sales. Missing promotion status is labeled `unknown`, and contradictory source records are labeled `conflicting`.

The first build reconciled **1,469,307 transaction lines**, **1,338,177 weekly rows**, and **$4,596,039.58 in retailer sales**.

## First promotion comparison

Store 364 displayed Soft Drinks SKU `5569230` in week 36. The baseline uses weeks 31 and 35, its last two confirmed weeks without a display. Three stores sold the same SKU, matched each week's mailer placement, had no display in the three selected weeks, and had a pre-event weekly average between half and twice the target store's average. A week with store transactions and a known promotion record but no recorded sales of this SKU contributes zero recorded sales.

The comparison stores' pooled sales went from a weekly baseline of **$25.00** to **$57.50**. Applying that change to store 364's **$9.00** baseline gives **$20.70 expected sales** versus **$22.50 actual sales**, an estimated **+$1.80 (+8.7%)**. Dropping one comparison store at a time moves expected sales between **$15.81 and $27.58**. The sign of the estimate changes, so this result is inconclusive. It covers the featured SKU in week 36.

## Category and post-promotion analysis

Screen six grocery categories for displays with confirmed no-display records in the preceding week and the following two weeks. The older baseline observation is the nearest documented no-display week from two to six weeks before the event. Comparison stores must have the same recorded mailer placement and no featured SKU display in all five observed weeks. Their pre-event sales for both the featured SKU and its category must fall between half and twice the featured store's sales. Each included event has at least three comparison stores. Weeks with category sales and a documented schedule can contribute zero recorded SKU sales.

Estimate weekly sales for the featured SKU and the rest of its category separately by scaling the comparison-store series to the promoted store's pre-event sales. Add the two components to get expected category sales. Net lift covers the display week and both following weeks. Recalculate net lift after removing one comparison store at a time to check whether its direction holds.

Twenty events passed the screening, including sixteen in Cheese and four in Soft Drinks. Category sales beat expectations during 13 events. Five of those gains were fully offset in the next two weeks. Across all 20 events, 7 had positive net lift across the control checks, 8 had negative net lift across the checks, and 5 were sensitive to which stores were included. Four events showed a gain for the featured SKU. In those four events, the rest of the category also came in above expectation. Other products had recorded displays in all 20 events, so category results represent the event context with overlapping activity. Some events share store-category weeks, so event-level lifts should not be summed as portfolio-wide revenue.

The script writes `data/processed/promotion_events.csv` with one row per event and `data/processed/promotion_weekly.csv` with one row per event and observed week. The weekly export retains calendar gaps between the two baseline observations.

## Power BI report

Run `.\.venv\Scripts\python.exe build_powerbi_report.py` after generating the CSVs, then open `powerbi/Retail Growth and Promotion Intelligence.pbip` in Power BI Desktop. Select **Home → Refresh** to import the two CSVs on the first open, then save the project. The model uses the `CsvFolder` Power Query parameter. If you move the project, regenerate it before customizing the report, or set `CsvFolder` to the new `data/processed` location from **Transform data → Edit parameters**.

- **Promotion Scorecard** has category and control-stability slicers, promotion counts, display-week gains, fully offset gains, and a per-event table for SKU, rest-of-category, display-week, post-display, and net lift.
- **Before, During & After** uses a single-promotion slicer, an actual-versus-expected weekly trend, comparable per-week phase averages, and a weekly breakdown. The promotion key is `Store : SKU : Week`.
- **Ask Promotions** provides the built-in natural-language Q&A visual for English questions on supported Power BI Desktop versions. Microsoft plans to retire this legacy feature in February 2027. [Q&A visual documentation](https://learn.microsoft.com/en-us/power-bi/visuals/power-bi-visualization-q-and-a)

After refresh, the model should have 20 promotions and 100 weekly observations. For promotion `429:1034686:34`, the display week lift should be **+$11.97**, the combined lift for the next two weeks **−$12.82**, and net category lift **−$0.85**.

If Desktop has already saved a project and changed its model format to TMDL, generate a fresh copy with `.\.venv\Scripts\python.exe build_powerbi_report.py --output-dir data/powerbi-fresh` and open the project in that folder. Refresh it and confirm that the scorecard shows **13 display-week gains** and **5 gains fully offset** with all filters cleared.

## Ask about promotions with Power BI Copilot

The Promotion Scorecard points to the native Copilot pane. The semantic model includes a Copilot data schema, business definitions, starter prompts, and measures for fully offset gains and possible product substitution. The dollar measures work at the promotion level because overlapping windows can count the same store-category sales more than once.

1. Reopen the PBIP and refresh the CSVs. In Power BI Desktop, sign in, choose **Copilot** on the ribbon, and select a Copilot-enabled workspace. Microsoft requires access to paid Fabric F2+ or Power BI Premium P1+ capacity with Copilot enabled. [Desktop requirements](https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-power-bi-desktop)
2. In **Prep data for AI**, confirm that the instructions and the schema for `Promotions` and `Weekly Sales` are present. The authoring files live in the semantic model’s `Copilot/` folder. If your Desktop build does not load that metadata, apply the supplied instructions and field selection in the same dialog. [Prep data for AI](https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-prepare-data-ai)
3. Open the Copilot pane and choose **Answer questions about the data** in the skill picker. Try the questions below and compare with the expected results from the CSVs. [Test Copilot in Desktop](https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-prepare-data-ai#test-your-copilot-tooling-changes)

| Ask Copilot | Expected result for the project data |
| --- | --- |
| How many promotions were analyzed by category? | 16 Cheese and 4 Soft Drinks. |
| How many display-week gains were fully offset in the next two weeks? | 5 of the 13 positive display-week category gains. |
| For promotion `429:1034686:34`, did the category gain hold after the display? | +$11.97 in the display week and −$12.82 over the next two weeks, for a net of −$0.85. |
| Show actual versus expected category sales by week and phase for promotion `429:1034686:34`. | Five observations across Before, During, and After. |
| How many events had a featured SKU gain while other products in its category declined? | 0 of 20 events met both conditions. |
