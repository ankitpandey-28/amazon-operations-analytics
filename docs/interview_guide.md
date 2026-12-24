# Interview Guide

What each module does, why it matters, and the questions it can lead to. Answers are short on purpose. Practise them in your own words, with the file open.

**Be open about the data.** Say early: "I simulated the data and planted problems in it, then checked that my analysis could find them without being told." It is honest, and it is also a good story about testing. Do not present the findings as real business results.

**Be open about how it was built.** This project was built with an AI assistant. Say so if asked, and only claim work you did yourself. Your strongest preparation is to understand, change and extend it: the exercises at the end are a start.

## 60-second summary

> I built a weekly business review system for a simulated e-commerce operation with 60,000 orders. It validates the data, calculates 13 KPIs in one place, and writes a weekly report with issues and owners. When a KPI drops, it finds which segment drove the change. For example, on-time delivery fell from 94.7% to 87.6%. One carrier in one region was 11% of volume but 98% of the drop. I removed that segment and the rest of the network was flat, which supports it as the driver. I would still ask the carrier for hub data before calling it the cause.

## 1. Data generation

- **What:** a simulation where orders pass through cancellation, a warehouse queue, a carrier and returns.
- **Why:** real operations data is private. A simulation also has known answers, so the analysis can be tested.
- **How:** each warehouse has a daily capacity. When orders exceed it, a backlog forms and deliveries become late. The delay comes from the process and is not added by hand.
- **Problem solved:** a safe dataset with realistic patterns.

**Q: How do you know your analysis works?** I planted five incidents and the analysis code never reads that file. A test checks that it finds the right segment for all five.
**Q: What is unrealistic about your data?** One product per order, no stock or staffing data, and incidents that start and stop cleanly. Real problems are messier and overlap.

## 2. Database and SQL

- **What:** six related tables and 30 queries.
- **Why:** SQL is how an analyst gets answers without waiting for someone else.
- **How:** orders and shipments hold events, and the other tables describe them. Foreign keys stop orphan records.
- **Problem solved:** consistent answers to repeated questions.

**Q: INNER JOIN or LEFT JOIN?** INNER keeps only matches. LEFT keeps every row on the left. I use LEFT from orders to shipments because cancelled orders have no shipment, and INNER would drop them and make the cancellation rate 0%.
**Q: WHERE or HAVING?** WHERE filters rows before grouping, HAVING filters groups after. Q07 uses HAVING to drop small lanes.
**Q: RANK, DENSE_RANK, ROW_NUMBER?** For a tie at the top: RANK gives 1, 1, 3. DENSE_RANK gives 1, 1, 2. ROW_NUMBER gives 1, 2, 3.
**Q: How do you calculate week-over-week change?** Group by week, then use LAG to get the previous week, and NULLIF to avoid dividing by zero (Q21).
**Q: How would you speed up a slow query?** Look for repeated work. An early version of Q11 recalculated each category average from the orders table for every product and took about 5 seconds. Aggregating once in a CTE fixed it. All 30 queries now run in about 5 seconds together.

## 3. KPI framework

- **What:** one place that defines and calculates each KPI.
- **Why:** when two reports disagree, managers stop trusting both.
- **How:** add up numerators and denominators first, divide last.
- **Problem solved:** arguments about whose number is right.

**Q: How do you define on-time delivery?** Shipments delivered on or before the promised date, divided by all shipments due that week, including those still undelivered. Counting only delivered parcels would hide the worst ones.
**Q: Why not average the weekly rates?** Week 1: 90 of 100. Week 2: 5 of 10. The average is 70%, the true rate is 95 of 110, or 86%.
**Q: Why is your return rate two weeks old?** Customers have 10 days to return. A recent week always looks good because the returns have not arrived yet.

## 4. Python analysis

- **What:** reusable functions for cleaning, KPIs and trends.
- **Why:** a function can be tested and reused. A long script cannot.
- **How:** one table with one row per order, and one function that groups it by any dimension.
- **Problem solved:** the same analysis every week without manual work.

**Q: How did you handle missing values?** It depends on the column. Missing region: filled from the customer record. Missing customer: kept, because the revenue is real. Invalid order date: quarantined, because a guess would distort trends.
**Q: How do you treat outliers?** I flag them and do not remove them. Order values are skewed, so I check on a log scale. A value that contradicts price x quantity is an error. A large but consistent order is a real sale.

## 5. Data quality

- **What:** 38 checks, a scorecard and a cleaning log.
- **Why:** a wrong number in front of a manager costs trust.
- **How:** validation only reports. Cleaning is a separate step that repairs or quarantines, and never changes raw files.
- **Problem solved:** knowing whether numbers can be trusted before they are sent.

**Q: What do you do with bad records?** Repair if there is one right answer, otherwise quarantine with a reason, and report the effect. Here 130 orders (0.22%) are excluded.
**Q: Why is the status not a clean pass after cleaning?** Sixty orders have no customer ID. I accept that and show it rather than hide it.

## 6. Weekly business review

- **What:** a two-page report with a summary, scorecard, issues, actions and owners.
- **Why:** it gives leaders one shared view of the week and who does what next.
- **How:** rules compare each KPI with last week and with its target, test whether the change is more than noise, and name the largest contributor.
- **Problem solved:** hours of manual work each week, and meetings that debate numbers and not actions.

**Q: A KPI fell 1 point. Do you raise it?** First I check whether it is within normal variation for that volume, then whether it misses the target. If neither, I watch it.
**Q: How do you avoid blaming the wrong team?** In the peak week, late parcels first looked like a carrier problem in East. The dispatch dates show they had already left the Kolkata warehouse late. So the report checks where the delay started before it names an owner (`find_driver` in `src/wbr/wbr.py`), and a test covers that week.

## 7. Root cause analysis

- **What:** five investigations.
- **Why:** "on-time fell 7 points" is a fact. "This lane fell, in transit and not at dispatch" is something a manager can act on.
- **How:** split the change by segment, isolate the driver, remove it and see whether the rest is flat, then test other explanations.
- **Problem solved:** effort goes to the right place.

**Q: Correlation or causation?** My data shows where and when a change is concentrated. It does not prove why. To confirm, I would need carrier hub logs or an experiment.
**Q: What is a mix effect?** The overall rate can fall although no segment got worse, because volume moved to a weaker segment. I separate that from real decline.
**Q: How would you investigate a KPI drop?** Check the data first. Confirm the size and the period. Split by dimension. Isolate the driver. Test alternatives. Estimate the impact. Recommend an action and say how to confirm the cause.

## 8. Tableau

- **What:** a workbook with six dashboards.
- **Why:** managers want to explore without asking for a new report.
- **How:** the files hold numerators and denominators, so rates stay correct under any filter.
- **Problem solved:** wrong totals in dashboards.

**Q: Have you used Tableau?** Answer truthfully. The workbook here was generated by code. Rebuild at least two dashboards by hand from the guide before the interview, so that you can say you have built one.
**Q: Why does your on-time chart not start at zero?** A line shows change, so a narrower axis helps. Bars show size, so they always start at zero.

## 9. Excel

- **What:** an eight-sheet workbook with live formulas.
- **Why:** many managers work in Excel.
- **How:** the Executive Summary uses INDEX and MATCH on the chosen week. Regional totals use SUMIFS.
- **Problem solved:** one file for reading, filtering and pivoting.

**Q: Why INDEX/MATCH and not VLOOKUP?** It can look in any direction and does not break when a column is inserted.
**Q: How did you check the workbook?** Excel recalculated every formula and I compared the results with Python. There were no differences.

## 10. Insights

- **What:** 12 insights with evidence, a recommendation, a size and assumptions.
- **Why:** analysis matters only if it changes a decision.
- **Problem solved:** knowing what to do first.

**Q: Give an example where the numbers changed your recommendation.** Moving volume away from the weakest carrier sounds obvious. But moving half of it would save about INR 9,000 in late-delivery cost and add about INR 79,000 in shipping. I recommended a small pilot on the worst lanes instead.

## Leadership Principles you can link to

| Principle | Example from this project |
|---|---|
| Dive Deep | Going from a network KPI to one carrier lane |
| Customer Obsession | Counting undelivered parcels as misses |
| Insist on the Highest Standards | SQL and Python must give the same numbers |
| Are Right, A Lot | Testing explanations that could prove the first idea wrong |
| Frugality | Rejecting a carrier change that costs more than it saves |

For behavioural questions, use real experiences as well. A project alone will not cover them.

## Practice before the interview

1. Open `database/queries/`, hide the SQL, read only the business question and write your own answer.
2. Explain on-time rate to someone outside the field in under a minute.
3. Change a target in `config/settings.yaml`, run `python main.py reports`, and explain what changed.
4. Pick any week in `reports/wbr/` and present it aloud in three minutes.
