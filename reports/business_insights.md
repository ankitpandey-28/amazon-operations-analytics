# Business Insights Report

> Simulated data, December 2025 to November 2026. Money values based on assumed unit costs are marked as such.

## Answers for management

| Question | Answer |
|---|---|
| What is performing well? | Cancellations, returns and delivery speed are within target for the year; BlueRoute Express is the most reliable delivery partner; Sale events raise revenue through volume, while order value falls. |
| What is performing poorly? | Cargonaut Freight is the weakest partner even in normal weeks; Ahmedabad FC is slow to dispatch all year, not only at peak; East is the region that needs most attention; Fashion drives returns, and size is the main reason; Cash on delivery orders are cancelled more often. |
| Which regions need attention? | East (87.1% on time for the year). |
| Which warehouses need improvement? | Kolkata FC (87.0% on time), Ahmedabad FC (92.7% on time). Ahmedabad FC also dispatches late in normal weeks (9.1% for the year). |
| Which partners are underperforming? | Cargonaut Freight (88.9% on time for the year). |
| What are the main risks? | Peak season capacity at Kolkata FC is the largest operational risk; Too much of one region depends on one carrier; Stock gaps at one site turn quickly into lost sales; Revenue relies heavily on Electronics. |
| What should come first? | 1. Peak capacity plan for Kolkata FC. 2. Backup carrier for the largest single-carrier lane. 3. Low-stock alerts that re-route orders. |

The order of priorities weighs how badly customers are affected as well as money. By estimated money alone the incidents rank: revenue declined (INR 917,903), cancellation rate increased (INR 334,914), return rate increased (INR 224,757), order backlog increased (INR 18,428), on-time delivery rate dropped (INR 12,723). Revenue and refund figures are not directly comparable with service-cost figures.

## Insights

### 1. Cancellations, returns and delivery speed are within target for the year

*Performing well*

- **Evidence:** Cancellation rate 3.3% (target 4%), return rate 6.4% (target 8%), average delivery 3.01 days (target 3.1).
- **Recommendation:** Keep current processes and use these as the baseline for alerts.
- **Size:** 4 of 4 of these KPIs on target
- **Assumptions:** Targets are assumptions set for this project.

### 2. BlueRoute Express is the most reliable delivery partner

*Performing well*

- **Evidence:** Outside the five incident periods it delivered 96.5% on time, against 94.6% for the median partner.
- **Recommendation:** Use it as first choice for overflow volume, after confirming it has spare capacity.
- **Size:** 6.2 percentage points better than the weakest partner
- **Assumptions:** Capacity and contract rates are not in the data.

### 3. Cargonaut Freight is the weakest partner even in normal weeks

*Needs attention*

- **Evidence:** It delivered 90.3% on time outside incident periods, on 4,936 shipments a year. It is also the cheapest at INR 40 per parcel against INR 72 for BlueRoute Express.
- **Recommendation:** Pilot moving part of its volume to BlueRoute Express on the worst lanes only. Moving half of everything would cost more than the late-delivery cost it saves.
- **Size:** Moving half: about 152 fewer late parcels (INR 9,128 saved) for INR 78,711 more shipping
- **Assumptions:** BlueRoute Express keeps its rate at higher volume. INR 60 per late delivery is a placeholder and excludes lost repeat sales.

### 4. Ahmedabad FC is slow to dispatch all year, not only at peak

*Needs attention*

- **Evidence:** Late dispatch is 9.0% in normal weeks, against 3.2% at the median other site and a 5% target.
- **Recommendation:** Run a time study of picking and packing there and copy the routine of a site that meets the target.
- **Size:** Matching the median site means about 324 fewer late dispatches a year
- **Assumptions:** Order mix is similar between sites.

### 5. East is the region that needs most attention

*Needs attention*

- **Evidence:** On-time rate is 87.1% for the year, against 95.4% for the median other region. 51% of its misses left the warehouse late.
- **Recommendation:** Fix site capacity first, then review carriers in East.
- **Size:** Reaching the 94% target means 503 more on-time deliveries a year
- **Assumptions:** Volume stays level.

### 6. Peak season capacity at Kolkata FC is the largest operational risk

*Risk*

- **Evidence:** Average week-end backlog went from 137 orders (21 Sep to 18 Oct 2026) to 260 (19 Oct to 08 Nov 2026), a change of +90%. Warehouse: Kolkata FC backlog went from 21 to 102 orders, 66% of the increase.
- **Recommendation:** Before the next peak, set a staffing plan for Kolkata FC based on forecast orders per day, agree an overflow rule that sends orders to another warehouse when backlog passes one day of capacity, and track backlog daily during sale events.
- **Size:** Kolkata FC's on-time rate went from 92.4% to 47.1%, about 307 extra late deliveries.
- **Assumptions:** The next peak has similar volume. Staffing data is needed to confirm the cause.

### 7. Too much of one region depends on one carrier

*Risk*

- **Evidence:** West / SwiftLine Logistics carries 44% of that region's shipments. When it slowed (02 Mar to 22 Mar 2026), network on-time delivery moved with it: from 94.71% to 87.57%.
- **Recommendation:** Cap any partner at 30% of a region and keep a tested backup.
- **Size:** About 212 more late or missing deliveries than the baseline rate would give over 3 weeks.
- **Assumptions:** The incident length would be similar without a backup.

### 8. Stock gaps at one site turn quickly into lost sales

*Risk*

- **Evidence:** Order Cancellation Rate moved from 2.98% (11 May to 07 Jun 2026) to 5.54% (08 Jun to 28 Jun 2026), a change of +2.56 pp. Reason codes: 'Out of stock' rose from 0.2% to 2.4% of all orders, which is 83% of the increase.
- **Recommendation:** Hide or re-route items when stock at the assigned warehouse is below safety level, let the sister warehouse in the region fulfil them, and review safety stock for the affected categories.
- **Size:** About 80 more cancelled orders than the baseline rate would give. At the driver segment's average cancelled order value of INR 4,187, about INR 334,914 of sales was lost.
- **Assumptions:** Customers did not reorder. Stock records are needed to confirm.

### 9. Fashion drives returns, and size is the main reason

*Needs attention*

- **Evidence:** Fashion is 24% of deliveries but 51% of returns, with a 13.7% return rate for the year. In the worst period (13 Apr to 03 May 2026) 'Wrong size or fit' returns reached 26.3% of deliveries.
- **Recommendation:** Add fit guidance to size-sensitive items and test it on half of the listings.
- **Size:** A 20% cut in Fashion returns is about 363 fewer returns and INR 50,820 less handling a year
- **Assumptions:** 20% is a planning assumption to be tested. INR 140 handling per return is a placeholder.

### 10. Revenue relies heavily on Electronics

*Risk*

- **Evidence:** Electronics is 17% of orders but 52% of revenue. When North / Electronics fell 79% (24 Aug to 13 Sep 2026), it made up 91% of the total revenue decline.
- **Recommendation:** Have the category manager review listings, price position and campaigns for this segment, then run a targeted recovery offer with a control group to measure lift.
- **Size:** Revenue was about INR 917,903 below the baseline run rate over 3 weeks, of which INR 838,708 came from North / Electronics.
- **Assumptions:** The earlier 4-week average would have continued.

### 11. Sale events raise revenue through volume, while order value falls

*Performing well*

- **Evidence:** Sale weeks average 1,655 orders against 1,034 in other weeks (+60%). Average order value is INR 2,006 against INR 2,201 (-9%).
- **Recommendation:** Judge events on margin as well as revenue, and test smaller discounts on items that sell anyway.
- **Size:** +46% revenue per week in sale weeks
- **Assumptions:** This compares different weeks and is not an experiment. Some orders may only have moved in time.

### 12. Cash on delivery orders are cancelled more often

*Needs attention*

- **Evidence:** 4.2% are cancelled, against 3.0% for prepaid orders.
- **Recommendation:** Send an order confirmation prompt for cash orders and offer a small prepaid incentive.
- **Size:** Matching prepaid means about 166 fewer cancellations a year
- **Assumptions:** The payment method may only reflect different customers, so test before rolling out.
