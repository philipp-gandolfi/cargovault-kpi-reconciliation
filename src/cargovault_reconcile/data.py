"""Monthly MODEL data from the kit, the released figures, and the three scenarios.

The data folder has the layout the reference calculations read: inbox_sequence/ with every
export and control file, and TradeLaneMap_MODEL.csv. Scenarios start from the clean data and
change a few lines on purpose, so every deviation has a known cause. Edits keep every other
byte of a file as it was, line endings included.
"""

from __future__ import annotations

import csv
import io
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from cargovault_reconcile.kit import Kit

FIRST_PERIOD = 202608
SCENARIOS = ("clean", "duplicate", "missing-vs-zero")
ZERO_LINE_ID = "FL99999901"


@dataclass
class Scenario:
    name: str
    summary: str
    changes: list[str] = field(default_factory=list)


def assemble(kit: Kit, out: Path) -> Path:
    """Copy the export and control files of the three steps and the trade-lane map into one folder."""
    inbox = out / "inbox_sequence"
    inbox.mkdir(parents=True, exist_ok=True)
    for step in sorted((kit.sample / "inbox_sequence").iterdir()):
        for source in sorted(step.glob("*.csv")):
            shutil.copy2(source, inbox / source.name)
    shutil.copy2(kit.sample / "TradeLaneMap_MODEL.csv", out / "TradeLaneMap_MODEL.csv")
    return out


def released(kit: Kit) -> dict[tuple[int, str], tuple[str, str]]:
    """The released figures: (period, measure) -> (value as released, label)."""
    rows = {}
    path = kit.sample / "expected_results" / "kpi_expected.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            rows[(int(row["ReportID"][4:10]), row["KPI_ID"])] = (row["Value"], row["Label"])
    return rows


def read_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def controls(inbox: Path) -> list[dict[str, str]]:
    """Every row of every control file, with the name of the control file that holds it."""
    rows = []
    for path in sorted(inbox.glob("CW_ExportControls_*.csv")):
        rows += [dict(row, ControlFile=path.name) for row in read_rows(path)[1]]
    return rows


def ending_of(line: str) -> str:
    return line[len(line.rstrip("\r\n")) :] or "\r\n"


def csv_line(fields: list[str], ending: str = "\r\n") -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator=ending).writerow(fields)
    return buffer.getvalue()


def edit_lines(path: Path, change: Callable[[list[str]], list[str]]) -> None:
    """Rewrite a file through `change`, which receives and returns its lines with their endings."""
    with path.open(encoding="utf-8", newline="") as handle:
        lines = handle.readlines()  # splits after \n, \r and \r\n only, as the csv module does
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write("".join(change(lines)))


def set_field(lines: list[str], number: int, column: str, value: str) -> None:
    """Set one field on physical line `number` (the header is line 1)."""
    header = next(csv.reader([lines[0]]))
    values = next(csv.reader([lines[number - 1]]))
    values[header.index(column)] = value
    lines[number - 1] = csv_line(values, ending_of(lines[number - 1]))


def august_file(inbox: Path, kind: str) -> str:
    """The export the calculations select for August 2026, by the selection rule of the kit."""
    from cargovault_reconcile.selection import select_sources

    return select_sources(inbox)[FIRST_PERIOD][kind]


def make(name: str, kit: Kit, out: Path) -> Scenario:
    if name not in SCENARIOS:
        raise ValueError(f"unknown scenario {name!r}; choose one of {', '.join(SCENARIOS)}")
    if out.exists():
        shutil.rmtree(out)
    assemble(kit, out)
    inbox = out / "inbox_sequence"
    if name == "clean":
        return Scenario(name, "The MODEL exports for August to October 2026, unchanged.")
    if name == "duplicate":
        return _duplicate(inbox)
    return _missing_vs_zero(inbox)


def _duplicate(inbox: Path) -> Scenario:
    shipments = august_file(inbox, "E01")
    _, rows = read_rows(inbox / shipments)
    candidates = [
        (index, row)
        for index, row in enumerate(rows)
        if row["ATDLocalDate"].startswith("2026-08")
        and row["IsCancelled"] == "0"
        and row["ServiceType"] == "FCL"
        and row["AllocatedFCLTEU"] not in ("", "0")
    ]
    index, row = min(candidates, key=lambda pair: pair[1]["ShipmentID"])
    number = index + 2  # the header is line 1

    def change(lines: list[str]) -> list[str]:
        return lines[:number] + [lines[number - 1]] + lines[number:]

    edit_lines(inbox / shipments, change)
    return Scenario(
        "duplicate",
        "The August shipment export lists one departed FCL house twice.",
        [
            f"{shipments}: line {number} ({row['ShipmentID']}, {row['AllocatedFCLTEU']} TEU) "
            f"repeated as line {number + 1}"
        ],
    )


def _missing_vs_zero(inbox: Path) -> Scenario:
    finance = august_file(inbox, "E02")
    header, rows = read_rows(inbox / finance)
    revenue = sorted(
        (row["FinanceLineID"], index)
        for index, row in enumerate(rows)
        if row["LineClass"] == "Revenue" and Decimal(row["AmountReport"]) > 0
    )
    _, blank_index = revenue[0]
    _, model_index = revenue[1]
    blank_row = rows[blank_index]
    amounts = ("AmountTxn", "AmountLocal", "AmountReport")
    zero_row = dict(rows[model_index], FinanceLineID=ZERO_LINE_ID, SourceLedgerLineID="GL99999901")
    zero_row.update({column: "0.00" for column in amounts})
    blank_number = blank_index + 2
    zero_number = len(rows) + 2

    def change(lines: list[str]) -> list[str]:
        lines = list(lines)
        for column in amounts:
            set_field(lines, blank_number, column, "")
        lines.append(csv_line([zero_row[column] for column in header], ending_of(lines[-1])))
        return lines

    edit_lines(inbox / finance, change)
    # The export set announces the zero line: its control file expects one row more, same totals.
    control = next(row for row in controls(inbox) if row["ExpectedFileName"] == finance)

    def announce(lines: list[str]) -> list[str]:
        lines = list(lines)
        for number in range(2, len(lines) + 1):
            record = next(csv.reader([lines[number - 1]]))
            if finance in record:
                header_fields = next(csv.reader([lines[0]]))
                expected = int(record[header_fields.index("ExpectedRows")])
                set_field(lines, number, "ExpectedRows", str(expected + 1))
        return lines

    edit_lines(inbox / control["ControlFile"], announce)
    return Scenario(
        "missing-vs-zero",
        "The August finance export lost one revenue amount and carries one genuine zero-amount line.",
        [
            f"{finance}: line {blank_number} ({blank_row['FinanceLineID']}) has empty amount fields, "
            f"originally {blank_row['AmountReport']} USD",
            f"{finance}: line {zero_number} ({ZERO_LINE_ID}) is a new revenue line of 0.00 USD, "
            f"announced in {control['ControlFile']} (ExpectedRows + 1)",
        ],
    )
