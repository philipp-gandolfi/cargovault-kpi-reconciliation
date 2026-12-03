"""Input checks on the exports a report reads: duplicate keys, missing values, control totals.

A missing value is an empty field where a measure needs a number. A valid zero is the number 0
written in that field. The two are never treated alike: a zero is counted, a missing value is an
error, because adding it as zero would hide the gap. Each export set comes with a control file
that announces the row count and control totals of every export; the checks recompute them.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from cargovault_reconcile.data import controls, read_rows
from cargovault_reconcile.selection import select_sources

Row = dict[str, str]

#: The key that identifies a row in each export.
KEYS = {
    "E01": "ShipmentID",
    "E02": "FinanceLineID",
    "E03": "ARItemID",
    "E04": "FinanceJobID",
    "E05": "UnbilledItemID",
    "E06": "CustomerCode",
}


def _always(row: Row) -> bool:
    return True


def _fcl(row: Row) -> bool:
    return row["ServiceType"] == "FCL"


def _air(row: Row) -> bool:
    return row["Mode"] == "AIR"


#: Numeric fields the measures read, and the rows for which each is required.
NUMERIC: dict[str, list[tuple[str, Callable[[Row], bool]]]] = {
    "E01": [("AllocatedFCLTEU", _fcl), ("AirChargeableKg", _air)],
    "E02": [("AmountReport", _always)],
    "E03": [("OpenAmountReport", _always)],
    "E05": [("BalanceReport", _always)],
}


@dataclass(frozen=True)
class Control:
    """A control field and how to recompute it from the export: the sum of `column` over the rows
    that `rows` selects, keeping only positive (sign 1) or negative (sign -1) values if `sign` is
    set. Without a column, the control is the number of rows."""

    field: str
    column: str = ""
    rows: Callable[[Row], bool] = _always
    sign: int = 0


CONTROLS = {
    "E01": [
        Control("ControlHouseCount"),
        Control("ControlFCLTEU", "AllocatedFCLTEU", _fcl),
        Control("ControlAirKg", "AirChargeableKg", _air),
    ],
    "E02": [
        Control("ControlRevenueUSD", "AmountReport", lambda row: row["LineClass"] == "Revenue"),
        Control("ControlDirectCostUSD", "AmountReport", lambda row: row["LineClass"] == "DirectCost"),
    ],
    "E03": [
        Control("ControlPositiveARUSD", "OpenAmountReport", sign=1),
        Control("ControlNegativeARUSD", "OpenAmountReport", sign=-1),
    ],
    "E05": [Control("ControlUnbilledUSD", "BalanceReport")],
}


@dataclass(frozen=True)
class Finding:
    file: str
    kind: str  # duplicate, missing, invalid, control, zero
    field: str
    lines: tuple[int, ...]  # physical lines, the header being line 1
    message: str
    periods: tuple[int, ...] = ()
    implied: Decimal | None = None  # control gap that one unreadable line would have to hold
    target: str = ""  # the column that line is missing

    @property
    def is_error(self) -> bool:
        return self.kind != "zero"

    @property
    def ident(self) -> tuple[str, str, str]:
        return (self.file, self.kind, self.field)


@dataclass(frozen=True)
class Source:
    kind: str
    periods: tuple[int, ...]
    rows: int


@dataclass
class InputReport:
    sources: dict[str, Source] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)

    @property
    def errors(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.is_error]

    @property
    def zeros(self) -> list[Finding]:
        return [finding for finding in self.findings if not finding.is_error]


def number(text: str) -> Decimal | None:
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def check(data: Path) -> InputReport:
    """Check every export the three report periods read, in file-name order."""
    inbox = data / "inbox_sequence"
    used: dict[tuple[str, str], list[int]] = defaultdict(list)
    for period, picks in select_sources(inbox).items():
        for kind, name in picks.items():
            used[(name, kind)].append(period)
    announced = {row["ExpectedFileName"]: row for row in controls(inbox)}
    report = InputReport()
    for (name, kind), periods in sorted(used.items()):
        _, rows = read_rows(inbox / name)
        report.sources[name] = Source(kind, tuple(periods), len(rows))
        report.findings += check_rows(name, kind, rows, announced.get(name, {}), tuple(periods))
    return report


def check_rows(
    name: str, kind: str, rows: list[Row], control: Row, periods: tuple[int, ...]
) -> list[Finding]:
    found: list[Finding] = []
    key = KEYS[kind]
    lines_of: dict[str, list[int]] = defaultdict(list)
    for index, row in enumerate(rows):
        lines_of[row[key]].append(index + 2)
    for value, lines in sorted(lines_of.items(), key=lambda item: item[1][0]):
        if len(lines) > 1:
            first = rows[lines[0] - 2]
            differ = sorted(
                {
                    column
                    for line in lines[1:]
                    for column, text in rows[line - 2].items()
                    if text != first[column]
                }
            )
            detail = "identical" if not differ else "they differ in " + ", ".join(differ)
            found.append(
                Finding(
                    name,
                    "duplicate",
                    key,
                    tuple(lines),
                    f"{key} {value} appears on {len(lines)} lines ({detail})",
                    periods,
                )
            )
    for index, row in enumerate(rows):
        for column, required in NUMERIC.get(kind, []):
            if not required(row):
                continue
            text = row[column].strip()
            if text == "":
                found.append(
                    Finding(
                        name,
                        "missing",
                        column,
                        (index + 2,),
                        f"{column} is empty: a missing value, not a zero",
                        periods,
                    )
                )
            elif number(text) is None:
                found.append(
                    Finding(
                        name, "invalid", column, (index + 2,), f"{column} is {text!r}, not a number", periods
                    )
                )
            elif number(text) == 0:
                found.append(
                    Finding(
                        name,
                        "zero",
                        column,
                        (index + 2,),
                        f"{column} is {text}: a valid zero, counted as 0",
                        periods,
                    )
                )
    if control:
        found += _controls(name, kind, rows, control, periods)
    return found


def _controls(name: str, kind: str, rows: list[Row], control: Row, periods: tuple[int, ...]) -> list[Finding]:
    found: list[Finding] = []
    expected_rows = control.get("ExpectedRows", "").strip()
    if expected_rows and int(expected_rows) != len(rows):
        found.append(
            Finding(
                name,
                "control",
                "ExpectedRows",
                (),
                f"ExpectedRows is {expected_rows}, the export has {len(rows)} rows",
                periods,
            )
        )
    for rule in CONTROLS.get(kind, []):
        announced = number(control.get(rule.field, ""))
        if announced is None:
            continue
        if not rule.column:
            actual, unreadable = Decimal(len(rows)), ()
        else:
            chosen = [(index, row) for index, row in enumerate(rows) if rule.rows(row)]
            values = [(index, number(row[rule.column])) for index, row in chosen]
            actual = sum(
                (
                    value
                    for _, value in values
                    if value is not None and (rule.sign == 0 or value * rule.sign > 0)
                ),
                Decimal(0),
            )
            unreadable = tuple(index + 2 for index, value in values if value is None)
        if actual == announced:
            continue
        gap = announced - actual
        implied = gap if len(unreadable) == 1 else None
        if rule.column:
            message = f"{rule.field} is {announced}, the export adds up to {actual} (gap {gap:+})"
        else:
            message = f"{rule.field} is {announced}, the export has {len(rows)} rows"
        if implied is not None:
            message += f"; line {unreadable[0]} has no readable {rule.column}"
        found.append(
            Finding(
                name,
                "control",
                rule.field,
                unreadable,
                message,
                periods,
                implied,
                rule.column if implied is not None else "",
            )
        )
    return found
