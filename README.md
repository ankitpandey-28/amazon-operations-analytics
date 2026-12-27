<div align="center">

# 📊 E-commerce Operations Analytics

<img src="docs/images/banner.jpg" alt="E-commerce Operations Analytics: from raw orders to a weekly business review" width="100%">

**Checks raw order data, calculates the KPIs, writes the weekly business review and finds out why a KPI changed.**

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)
![Tableau](https://img.shields.io/badge/Tableau-6_dashboards-E97627)
![Tests](https://img.shields.io/badge/tests-35_passing-2EA44F)
![Data: simulated](https://img.shields.io/badge/data-simulated-lightgrey)

[Example](#-one-question-answered) · [Dashboards](#-dashboards) · [What it does](#-what-it-does) · [Findings](#-main-findings-simulated-data) · [Run it](#-run-it) · [Where to look](#-where-to-look) · [Limits](#-known-limits)

</div>

> [!NOTE]
> **The data is simulated.** A Python generator creates it for this portfolio project. It is not Amazon data, and the project
> is not affiliated with Amazon. Company names in the data are fictional. Targets and unit costs are assumptions.

## 🔎 One question, answered

**Why did on-time delivery fall from 94.7% to 87.6% in March?**

<img src="docs/images/tableau_rca.png" alt="Root cause dashboard: West / SwiftLine Logistics explains 98% of the drop" width="100%">

One carrier in one region, **SwiftLine Logistics in the West**, handled 11% of the volume but accounts for **98% of the drop**.
Everywhere else stayed level, so changing every carrier would have been the wrong fix.

The generator plants five incidents like this one. The analysis code never reads where they are, and a test checks that it finds
the right segment for all five.

## 🖥️ Dashboards

<table>
  <tr>
    <td width="50%"><img src="docs/images/tableau_executive.png" alt="Executive dashboard with revenue, on-time rate, cancellations and backlog"></td>
    <td width="50%"><img src="docs/images/tableau_warehouse.png" alt="Warehouse dashboard with late dispatch, on-time rate and backlog"></td>
  </tr>
  <tr>
    <td align="center"><b>Executive:</b> the week at a glance</td>
    <td align="center"><b>Warehouses:</b> who falls behind, and when</td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/tableau_partner.png" alt="Delivery partner dashboard with on-time rate by partner and lane"></td>
    <td width="50%"><img src="docs/images/tableau_wbr.png" alt="Weekly business review with a KPI scorecard"></td>
  </tr>
  <tr>
    <td align="center"><b>Delivery partners:</b> the weakest lanes</td>
    <td align="center"><b>Weekly review:</b> each KPI against its target</td>
  </tr>
</table>

Made in Tableau. There is also a [regional dashboard](docs/images/tableau_regional.png).

## ⚙️ How it works

```mermaid
flowchart LR
    A[Raw orders and shipments] --> B[38 quality checks]
    B --> C[Clean data]
    B --> Q[Quarantine and log]
    C --> D[(PostgreSQL)] --> E[30 SQL queries]
    C --> F[13 KPIs]
    F --> G[Weekly reviews]
    F --> H[Root cause analysis]
    F --> I[Excel and Tableau]
    E <-. tests compare .-> F
```

## ✨ What it does

| Area | Result |
|---|---|
| Data | 60,042 raw order rows and 57,902 shipments over 52 reporting weeks, with 660 planted faults |
| Data quality | 38 checks find every planted fault. Bad rows are repaired or quarantined, and every decision is logged |
| Database | PostgreSQL with 6 related tables, constraints and indexes |
| SQL | 30 business queries, from joins to window functions |
| KPIs | 13 KPIs with a written numerator, denominator, exclusions and period |
| WBR | 49 weekly reviews in Excel, PDF and CSV, with issues, owners and due dates |
| Root cause analysis | 5 investigations with evidence, rejected explanations and business impact |
| Reporting | 8-sheet Excel workbook with live formulas, 6 Tableau dashboards, 12 business insights |
| Tests | 35 automated tests, including SQL and pandas giving the same KPI values |

## 🔍 Main findings (simulated data)

| Finding | Evidence |
|---|---|
| One carrier lane caused the March on-time drop | On-time fell from 94.7% to 87.6%. West / SwiftLine Logistics was 11% of volume and 98% of the change. Everywhere else stayed level |
| Stock gaps caused the June cancellation spike | Two categories at Bengaluru FC were 4% of orders and 87% of the increase, mostly "Out of stock" |
| Kolkata FC could not keep up at peak | Its on-time rate fell from 92.4% to 47.1%. Other sites with similar growth held steady |
| Moving volume to a better carrier is not always worth it | Moving half of the weakest carrier's volume saves about INR 9,000 in late-delivery cost and adds about INR 79,000 in shipping |

These are strong associations, not proven causes. Each investigation lists what is needed to confirm it.

## 🚀 Run it

You need Python and PostgreSQL installed. Built and tested with Python 3.13 and PostgreSQL 18 on Windows 11. The commands are for Windows PowerShell.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py all        # 1 to 3 minutes
python -m pytest          # run the tests
python main.py db-stop    # stop the project database when you are done
```

If PowerShell blocks the activate script, skip that line and use `.venv\Scripts\python` instead of `python`.

The first run creates a private PostgreSQL instance inside the project (`.pgdata/`, port 5433) with a generated password in `.env`. It does not touch PostgreSQL or MySQL servers you already have. To use your own server, copy `.env.example` to `.env` before the first run, set `DB_MANAGED=external` and fill in your details. The database must already exist, and **loading replaces the `ops` schema in it**.

| Command | What it does |
|---|---|
| `python main.py wbr --week 2026-10-28` | Review for the week containing that date |
| `python main.py wbr --week all` | All reviews |
| `python main.py sql` | Run the 30 queries |
| `python main.py reports` | Root cause analysis, insights, Excel, Tableau files, documents |
| `python main.py db-start` / `db-stop` | Start or stop the project database |

## 📁 Where to look

| File | Content |
|---|---|
| [reports/business_insights.md](reports/business_insights.md) | Findings for management |
| [reports/wbr/2026-W48/](reports/wbr/2026-W48/) | Latest weekly review |
| [reports/data_quality/data_quality_report.md](reports/data_quality/data_quality_report.md) | Validation results and cleaning decisions |
| `excel/operations_analysis.xlsx` | Management workbook. Change the yellow week cell |
| `tableau/operations_dashboards.twbx` | Six dashboards. Open with Tableau Public 2025.1 or newer |
| [docs/root_cause_analysis.md](docs/root_cause_analysis.md) | Five investigations |
| [docs/sql_documentation.md](docs/sql_documentation.md) | 30 queries with results |
| [docs/kpi_definitions.md](docs/kpi_definitions.md) | KPI definitions |
| [docs/data_dictionary.md](docs/data_dictionary.md) | Tables and columns |
| [docs/tableau_guide.md](docs/tableau_guide.md) | How the six dashboards work and how to publish them |
| [docs/project_architecture.md](docs/project_architecture.md) | Structure and design decisions |
| [docs/business_requirements.md](docs/business_requirements.md) | Users, requirements, limits |
| [docs/interview_guide.md](docs/interview_guide.md) | Explanation of each module and practice questions |

## 🚧 Known limits

- One year of data, so no year-on-year comparison.
- One product line and one shipment for each order.
- No data on stock, staffing, web traffic or margin, so some causes stay hypotheses.
- The Tableau workbook is built but not published online.

## 👤 Author

**Ankit Pandey** · [GitHub](https://github.com/ankitpandey-28) · [LinkedIn](https://www.linkedin.com/in/ankitpandey28/)

<div align="center">
<br>
<b>If you find this project useful, consider giving it a ⭐</b>
</div>
