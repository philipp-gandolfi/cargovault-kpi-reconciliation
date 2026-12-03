"""Check the inputs, run both calculations, compare with the release, and explain each deviation.

Every input error that has an automatic repair is repaired alone in a copy of the data folder;
both calculations run again, and each deviation that closes is attributed to that error. A last
run applies all repairs together. Whatever no repair closes stays unexplained.

Repairs are hypotheses, never corrections of the data: a duplicate line is dropped (the first
line is kept), and a missing amount is filled with the gap in its export's control total, which
is the only value that the control file allows when exactly one line is unreadable.
"""

from __future__ import annotations

import shutil
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from cargovault_reconcile import calc
from cargovault_reconcile.calc import Key
from cargovault_reconcile.checks import Finding, InputReport, check
from cargovault_reconcile.data import edit_lines, released, set_field
from cargovault_reconcile.kit import Kit


@dataclass(frozen=True)
class Repair:
    finding: Finding
    action: str
    remove: tuple[int, ...] = ()
    fill: tuple[int, str, str] | None = None  # line, column, value


def apply(data: Path, repairs: list[Repair] | tuple[Repair, ...]) -> None:
    """Apply repairs to a data folder: fills first, then all removals of a file in one pass."""
    by_file: dict[str, list[Repair]] = defaultdict(list)
    for repair in repairs:
        by_file[repair.finding.file].append(repair)
    for name, group in by_file.items():
        drop = {line for repair in group for line in repair.remove}
        fills = [repair.fill for repair in group if repair.fill]

        def change(lines: list[str], drop: set[int] = drop, fills: list = fills) -> list[str]:
            lines = list(lines)
            for line, column, value in fills:
                set_field(lines, line, column, value)
            return [text for number, text in enumerate(lines, start=1) if number not in drop]

        edit_lines(data / "inbox_sequence" / name, change)


def plan(inputs: InputReport) -> tuple[list[Repair], list[Finding]]:
    """Repairs to try, and the input errors that have none."""
    gaps = {
        (f.file, f.target, f.lines[0]): f
        for f in inputs.findings
        if f.kind == "control" and f.implied is not None
    }
    repairs: list[Repair] = []
    without: list[Finding] = []
    for finding in inputs.errors:
        if finding.kind == "duplicate":
            later = finding.lines[1:]
            words = "line " if len(later) == 1 else "lines "
            repairs.append(
                Repair(
                    finding,
                    f"remove {words}{', '.join(map(str, later))}, keep line {finding.lines[0]}",
                    remove=later,
                )
            )
        elif finding.kind in ("missing", "invalid"):
            gap = gaps.get((finding.file, finding.field, finding.lines[0]))
            if gap is None or gap.implied is None:
                without.append(finding)
                continue
            value = format(gap.implied, "f")
            repairs.append(
                Repair(
                    finding,
                    f"fill {finding.field} on line {finding.lines[0]} with {value}, the gap in {gap.field}",
                    fill=(finding.lines[0], finding.field, value),
                )
            )
    return repairs, without


@dataclass
class Outcome:
    """What one repair, or all repairs together, change when both calculations run again."""

    repairs: tuple[Repair, ...]
    restored: list[Key] = field(default_factory=list)  # deviations that close
    recovered: dict[str, int] = field(default_factory=dict)  # calculation that runs again -> figures matching
    remaining: list[Key] = field(default_factory=list)  # deviations still open, new ones included
    failing: list[str] = field(default_factory=list)  # calculations that still stop
    resolved: list[Finding] = field(default_factory=list)  # control findings that disappear
    open_controls: list[Finding] = field(default_factory=list)  # control findings still there


@dataclass
class Result:
    inputs: InputReport
    runs: dict[str, calc.Run]
    figures: list[calc.Figure]
    repairs: list[Repair]
    without_repair: list[Finding]
    outcomes: list[Outcome]  # one per repair, in the order of the repairs
    combined: Outcome | None  # all repairs together, when there is more than one

    @property
    def deviations(self) -> list[Key]:
        return calc.deviations(self.figures)

    @property
    def failures(self) -> list[str]:
        return [name for name, run in self.runs.items() if run.failed]

    @property
    def final(self) -> Outcome | None:
        if self.combined is not None:
            return self.combined
        return self.outcomes[0] if self.outcomes else None

    @property
    def unexplained(self) -> list[Key]:
        if self.final is None:
            return self.deviations
        return list(self.final.remaining)

    @property
    def unexplained_failures(self) -> list[str]:
        if self.final is None:
            return self.failures
        return list(self.final.failing)

    @property
    def open_findings(self) -> list[Finding]:
        """Input errors that no repair accounts for: those without a repair and open controls."""
        controls = (
            self.final.open_controls if self.final else [f for f in self.inputs.errors if f.kind == "control"]
        )
        return self.without_repair + controls

    @property
    def explained(self) -> bool:
        return not (self.unexplained or self.unexplained_failures)

    @property
    def releasable(self) -> bool:
        return not (self.inputs.errors or self.failures or self.deviations)


def recalculate(kit: Kit, data: Path) -> tuple[dict[str, calc.Run], list[calc.Figure]]:
    runs = {name: calc.run(kit, name, data) for name in calc.CALCULATIONS}
    return runs, calc.compare(released(kit), runs)


def _try(
    kit: Kit,
    data: Path,
    repairs: tuple[Repair, ...],
    inputs: InputReport,
    runs: dict[str, calc.Run],
    figures: list[calc.Figure],
) -> Outcome:
    with tempfile.TemporaryDirectory(prefix="cargovault-repair-") as folder:
        copy = Path(folder) / "data"
        shutil.copytree(data, copy)
        apply(copy, repairs)
        after_inputs = check(copy)
        after_runs, after_figures = recalculate(kit, copy)
    after = calc.deviations(after_figures)
    before_controls = [f for f in inputs.findings if f.kind == "control"]
    after_controls = {f.ident for f in after_inputs.findings if f.kind == "control"}
    return Outcome(
        repairs,
        restored=[key for key in calc.deviations(figures) if key not in after],
        recovered={
            name: sum(f.state(name) == "match" for f in after_figures)
            for name, run in runs.items()
            if run.failed and not after_runs[name].failed
        },
        remaining=after,
        failing=[name for name, run in after_runs.items() if run.failed],
        resolved=[f for f in before_controls if f.ident not in after_controls],
        open_controls=[f for f in before_controls if f.ident in after_controls],
    )


def reconcile(kit: Kit, data: Path) -> Result:
    inputs = check(data)
    runs, figures = recalculate(kit, data)
    repairs, without = plan(inputs)
    outcomes = [_try(kit, data, (repair,), inputs, runs, figures) for repair in repairs]
    combined = _try(kit, data, tuple(repairs), inputs, runs, figures) if len(repairs) > 1 else None
    return Result(inputs, runs, figures, repairs, without, outcomes, combined)
