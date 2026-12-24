import openpyxl
import pandas as pd
import pytest

from src.common.config import EXCEL, REPORTS, TABLEAU, wbr_weeks, week_label
from src.wbr import wbr

SHEETS = ["Executive Summary", "KPI Metrics", "Weekly Trends", "Regional Analysis", "Warehouse Analysis", "Delivery Analysis", "Data Quality", "Root Cause Analysis"]


@pytest.fixture(scope="module")
def context(fact):
    return wbr.build_context(fact)


def test_scorecard_matches_weekly_kpis(context, weekly):
    week = wbr_weeks()[-1]
    card = wbr.scorecard(context, week).set_index("key")
    row = weekly.set_index("week_start").loc[week]
    assert card.loc["orders", "this_week"] == row["orders"]
    assert card.loc["return_rate", "this_week"] == row["return_rate_reported"]   # lagged cohort


def test_every_week_builds(context):
    for week in wbr_weeks():
        pack = wbr.build(context, week)
        assert len(pack["scorecard"]) == 10 and pack["scorecard"]["this_week"].notna().all()
        assert len(pack["summary"]) >= 4


def test_late_dispatch_is_not_blamed_on_the_carrier(context):
    """In the labour shortage week most misses left the site late, so the action belongs to the warehouse."""
    found = wbr.build(context, "2026-10-26")["issues"].set_index("kpi")
    assert found.loc["On-Time Delivery Rate", "owner"] == "Warehouse operations manager"
    assert "Kolkata FC" in found.loc["On-Time Delivery Rate", "action"]


def test_carrier_problem_goes_to_transport(context):
    found = wbr.build(context, "2026-03-09")["issues"].set_index("kpi")
    assert found.loc["On-Time Delivery Rate", "owner"] == "Transportation manager"
    assert "SwiftLine" in found.loc["On-Time Delivery Rate", "action"]


def test_wbr_files_exist_for_every_week():
    folder = REPORTS / "wbr"
    if not folder.exists():
        pytest.skip("run `python main.py wbr --week all` first")
    for week in wbr_weeks():
        label = week_label(week)
        assert (folder / label / f"WBR_{label}.xlsx").stat().st_size > 5000, label
        assert (folder / label / f"WBR_{label}.pdf").read_bytes()[:4] == b"%PDF", label


def test_workbook_sheets_and_values():
    path = EXCEL / "operations_analysis.xlsx"
    if not path.exists():
        pytest.skip("run `python main.py reports` first")
    book = openpyxl.load_workbook(path, data_only=True, read_only=True)
    assert book.sheetnames == SHEETS
    for sheet in book:
        for row in sheet.iter_rows(values_only=True):
            assert not any(isinstance(v, str) and v.startswith("#") for v in row), sheet.title


def test_tableau_files_agree_with_kpis(weekly):
    if not (TABLEAU / "1_executive_kpi.csv").exists():
        pytest.skip("run `python main.py reports` first")
    due = weekly["due"].sum()
    for name in ("1_executive_kpi", "2_regional_performance", "3_warehouse_performance", "4_delivery_partner"):
        assert pd.read_csv(TABLEAU / f"{name}.csv")["due"].sum() == due, name


def test_tableau_workbook_is_complete():
    import xml.etree.ElementTree as ET
    import zipfile
    from src.reporting.tableau_workbook import CALCS, OUT
    if not OUT.exists():
        pytest.skip("run `python main.py reports` first")
    with zipfile.ZipFile(OUT) as z:
        assert {f"Data/Extracts/{f}.hyper" for f in CALCS} <= set(z.namelist())
        book = ET.fromstring(z.read("operations_dashboards.twb"))
    sheets = {w.get("name") for w in book.find("worksheets")}
    boards = book.find("dashboards")
    assert len(boards) == 6
    for board in boards:
        assert {z.get("name") for z in board.iter("zone") if z.get("name")} <= sheets
    formulas = [c.get("formula") for c in book.iter("calculation")]
    assert formulas and not any("AVG(" in f for f in formulas)      # rates are never averaged


def test_every_investigation_shows_its_driver_in_tableau():
    path = TABLEAU / "6_root_cause_analysis.csv"
    if not path.exists():
        pytest.skip("run `python main.py reports` first")
    main = pd.read_csv(path).query("dimension == 'main segments' and rank <= 8")
    assert main.groupby("investigation")["is_driver"].any().sum() == 5
