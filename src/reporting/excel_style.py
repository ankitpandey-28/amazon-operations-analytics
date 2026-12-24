"""Shared Excel look: fonts, number formats, tables and status colours."""
from __future__ import annotations

import pandas as pd

from src.common.config import settings
from src.kpi.definitions import BY_KEY

FONT = "Arial"
NUMBER = {"int": "#,##0", "money": "#,##0", "pct": "0.0%", "days": "0.00", "date": "yyyy-mm-dd", "signed_pct": "+0.0%;-0.0%;0.0%", "text": "General", "decimal": "0.00"}
SIGNED = {"int": "+#,##0;-#,##0;0", "money": "+#,##0;-#,##0;0", "days": "+0.00;-0.00;0.00"}


def number_format(col: str) -> str:
    """Format name for a data column."""
    if col in BY_KEY:
        return BY_KEY[col].fmt
    if col in NUMBER:
        return col
    if col in ("week_start",):
        return "date"
    if col.endswith(("_rate", "_pct", "share_of_change", "_share")):
        return "pct"
    return "int"


class Styles:
    def __init__(self, book):
        self.book, self._cache = book, {}
        make = lambda **k: book.add_format({"font_name": FONT, "font_size": 10, "valign": "vcenter", **k})
        self.make = make
        self.title = make(font_size=15, bold=True, font_color="#191919")
        self.note = make(font_size=9, font_color="#666666")
        self.section = make(font_size=11.5, bold=True, font_color="#1757ac")
        self.header = make(bold=True, font_color="#ffffff", bg_color="#1757ac", text_wrap=True, align="center", border=1, border_color="#d9dee5")
        self.text = make(border=1, border_color="#e3e7ec")
        self.wrap = make(text_wrap=True, valign="top", border=1, border_color="#e3e7ec")
        self.signed_pct = make(num_format=NUMBER["signed_pct"], border=1, border_color="#e3e7ec")
        self.pp = make(num_format='+0.0" pp";-0.0" pp";0.0" pp"', border=1, border_color="#e3e7ec")
        self.input = make(bold=True, font_color="#0000ff", bg_color="#fff8d6", border=1, border_color="#c9a400", num_format="yyyy-mm-dd", align="center")
        self.good = book.add_format({"font_color": "#006c10", "bg_color": "#e2f5e5"})
        self.bad = book.add_format({"font_color": "#a61c1d", "bg_color": "#fde5e5"})
        self.warn = book.add_format({"font_color": "#7a5200", "bg_color": "#fff1cc"})

    def num(self, fmt: str, signed=False):
        key = (fmt, signed)
        if key not in self._cache:
            self._cache[key] = self.make(num_format=(SIGNED if signed else NUMBER)[fmt], border=1, border_color="#e3e7ec")
        return self._cache[key]

    def sheet(self, name, title, note, widths):
        ws = self.book.add_worksheet(name)
        ws.hide_gridlines(2)
        ws.write(0, 0, title, self.title)
        ws.set_row(0, 24)
        ws.write(1, 0, note, self.note)
        for i, w in enumerate(widths):
            ws.set_column(i, i, w)
        ws.set_landscape()
        ws.fit_to_pages(1, 0)
        return ws

    def status_rules(self, ws, r1, c1, r2, c2):
        for words, fmt in ((("Improving", "On target", "PASS"), self.good), (("Declining", "Missed target", "FAIL"), self.bad), (("WARN",), self.warn)):
            for word in words:
                ws.conditional_format(r1, c1, r2, c2, {"type": "cell", "criteria": "==", "value": f'"{word}"', "format": fmt})

    def target_rule(self, ws, r1, r2, col_index, col):
        """Red when a KPI cell misses its target. Blank cells are left alone."""
        spec = settings()["targets"].get(col)
        if not spec or col == "backlog_orders":   # the backlog target is network-wide, not per site
            return
        ws.conditional_format(r1, col_index, r2, col_index, {"type": "blanks", "stop_if_true": True, "format": self.book.add_format()})
        ws.conditional_format(r1, col_index, r2, col_index, {"type": "cell", "criteria": "<" if spec["direction"] == "higher" else ">", "value": spec["target"], "format": self.bad})

    def table(self, ws, row, frame: pd.DataFrame, headers, columns, name=None, formulas=None, pp_columns=(), filters=True, freeze=True, col=0):
        """Write a DataFrame as a native Excel table with formats and target colours. Returns the last row."""
        formulas, specs, last = formulas or {}, [], row + len(frame)
        text = lambda j: not pd.api.types.is_numeric_dtype(frame.iloc[:, j]) and not pd.api.types.is_datetime64_any_dtype(frame.iloc[:, j])
        for j, (head, key) in enumerate(zip(headers, columns)):
            source = frame.columns[j]
            fmt = self.pp if source in pp_columns else self.text if text(j) else self.signed_pct if key == "signed_pct" else self.num(number_format(key))
            specs.append({"header": head, "header_format": self.header, "format": fmt})
            for i, v in enumerate(frame.iloc[:, j], start=row + 1):
                if source in formulas:
                    ws.write_formula(i, col + j, formulas[source](i + 1), fmt, "" if pd.isna(v) else v)
                elif pd.isna(v):
                    ws.write_blank(i, col + j, None, fmt)
                elif isinstance(v, pd.Timestamp):
                    ws.write_datetime(i, col + j, v.to_pydatetime(), fmt)
                elif isinstance(v, str):
                    ws.write_string(i, col + j, v, fmt)
                else:
                    ws.write_number(i, col + j, float(v) * (100 if source in pp_columns else 1), fmt)
            self.target_rule(ws, row + 1, last, col + j, source)
            if source.endswith("_change"):
                ws.conditional_format(row + 1, col + j, last, col + j, {"type": "cell", "criteria": ">", "value": 0, "format": self.good})
                ws.conditional_format(row + 1, col + j, last, col + j, {"type": "cell", "criteria": "<", "value": 0, "format": self.bad})
        options = {"columns": specs, "style": None, "autofilter": filters}
        if name:
            options["name"] = name
        ws.add_table(row, col, last, col + len(headers) - 1, options)
        ws.set_row(row, 30)
        if freeze:
            ws.freeze_panes(row + 1, 1)
        return last
