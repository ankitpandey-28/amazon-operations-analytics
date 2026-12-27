<div align="center">

# 📊 E-commerce Operations Analytics & WBR Automation

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)
![Tableau](https://img.shields.io/badge/Tableau-6_dashboards-E97627)
![Data: simulated](https://img.shields.io/badge/data-simulated-lightgrey)

[What it does](#-what-it-does) · [Findings](#-main-findings-simulated-data) · [Run it](#-run-it) · [Where to look](#-where-to-look) · [Limits](#-known-limits)

</div>

An end-to-end business analyst project. It takes raw order and shipment data, checks its quality, calculates KPIs, writes a weekly business review (WBR) and investigates why KPIs changed.

> **The data is simulated.** A Python generator creates it for this portfolio project. It is not Amazon data, and the project is not affiliated with Amazon. Company names in the data are fictional. Targets and unit costs are assumptions.

![Executive dashboard in Tableau](docs/images/tableau_executive.png)

*Executive dashboard in Tableau Public.*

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
python main.py all        # about 1 minute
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
