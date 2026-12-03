"""Which export each period reads, by the selection rule of the kit's reference calculations.

E01 is the latest daily shipment snapshot taken before the report was prepared, E02 the latest
finance export of the period exported before that time, E03 to E06 the month-end set. A test
keeps PERIODS equal to the constants of reference calculation B.
"""

from __future__ import annotations

from pathlib import Path

from cargovault_reconcile.data import controls

PERIODS = {
    202608: ("2026-08-31", "2026-09-04T14:00:00Z"),
    202609: ("2026-09-30", "2026-10-06T14:00:00Z"),
    202610: ("2026-10-31", "2026-11-05T15:00:00Z"),
}
KINDS = ("E01", "E02", "E03", "E04", "E05", "E06")


def select_sources(inbox: Path) -> dict[int, dict[str, str]]:
    manifest = controls(inbox)
    chosen: dict[int, dict[str, str]] = {}
    for period, (_, prep) in PERIODS.items():
        picks = {}
        snapshots = [row for row in manifest if row["SourceKind"] == "E01" and row["SourceAsOfUTC"] <= prep]
        picks["E01"] = max(snapshots, key=lambda row: row["SourceAsOfUTC"])["ExpectedFileName"]
        finance = [
            row
            for row in manifest
            if row["SourceKind"] == "E02"
            and row["FinancePeriodYM"] == str(period)
            and row["ExportedAtUTC"] <= prep
        ]
        picks["E02"] = max(finance, key=lambda row: row["ExportedAtUTC"])["ExpectedFileName"]
        for kind in KINDS[2:]:
            picks[kind] = next(
                row["ExpectedFileName"]
                for row in manifest
                if row["ExportSetID"] == f"MEND-{period}" and row["SourceKind"] == kind
            )
        chosen[period] = picks
    return chosen
