# Project Architecture

```mermaid
flowchart LR
    G[Data generator] --> R[(data/raw)]
    R --> V[Validation]
    V --> C[Cleaning]
    C --> P[(data/processed)]
    C --> Q[(Quarantine and cleaning log)]
    P --> DB[(PostgreSQL)]
    DB --> S[30 SQL queries]
    P --> F[KPI engine]
    F --> W[Weekly reviews]
    F --> A[Root cause analysis]
    F --> T[Tableau files]
    A --> I[Insights]
    F --> X[Excel workbook]
    A --> X
    S <-. tests compare .-> F
```

## Modules

| Folder | Responsibility |
|---|---|
| `src/common` | Settings, paths, logging, database connection |
| `src/data_generation` | Simulates demand, cancellations, warehouse queues, carriers and returns, then plants data faults |
| `src/validation` | 38 checks, scorecard, unusual-KPI check. Reports only, never changes data |
| `src/data_cleaning` | Repairs what can be derived, quarantines the rest, logs every decision |
| `src/kpi` | KPI definitions and the only place KPIs are calculated |
| `src/analytics` | Change decomposition, significance test, SQL runner |
| `src/root_cause_analysis` | Finds the worst period per KPI, isolates drivers, tests alternatives |
| `src/wbr` | Weekly scorecard, issues, actions and summary text |
| `src/reporting` | Excel, PDF, charts, Tableau workbook and files, insights and generated documents |

## Design decisions

| Decision | Reason |
|---|---|
| PostgreSQL in a private project instance (port 5433) | Your existing MySQL and PostgreSQL servers need passwords this project should not ask for. The private instance has its own data folder (`.pgdata`) and a generated password in `.env`. Set `DB_MANAGED=external` to use another server |
| Add up numerators and denominators, divide last | Averaging percentages gives small weeks too much weight |
| On-time rate uses the due date and counts undelivered parcels as misses | Counting only delivered parcels hides the worst cases |
| Return rate is reported two weeks late | Recent deliveries have not had time to be returned, so an early figure would look falsely good |
| The extract is taken 3 days after the week ends | Late cancellations are included |
| WBR checks where a parcel was delayed before naming an owner | A parcel that left the warehouse late is not the carrier's fault |
| First 3 weeks have no WBR | The simulation starts empty, so early deliveries are not representative |
| Analysis code never reads the planted incidents | Otherwise the root cause analysis would prove nothing |

## Database

Six tables with primary keys, foreign keys and CHECK constraints (`database/schema.sql`). PostgreSQL does not index foreign keys itself, so `database/indexes.sql` adds them, plus a partial index for undelivered parcels. `v_fulfilment` joins the tables once for most queries. See [data_dictionary.md](data_dictionary.md) for the diagram.

Orders are loaded in a single transaction. If any row breaks a constraint, the previous load stays in place.
