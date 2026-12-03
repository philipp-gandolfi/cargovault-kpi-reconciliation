"""The reconciliation report, in Markdown that also reads well in a terminal."""

from __future__ import annotations

import calendar
from collections import Counter

from cargovault_reconcile import calc
from cargovault_reconcile.calc import Key
from cargovault_reconcile.checks import Finding
from cargovault_reconcile.data import Scenario
from cargovault_reconcile.kit import COMMIT, EDITION, Kit
from cargovault_reconcile.reconcile import Outcome, Result

NAMES = {"A": "A (pandas)", "B": "B (SQLite)"}
CHECKS = {
    "duplicate": "duplicate key",
    "missing": "missing value",
    "invalid": "unreadable value",
    "control": "control mismatch",
}
PLURALS = {
    "duplicate": "duplicate keys",
    "missing": "missing values",
    "invalid": "unreadable values",
    "control": "control mismatches",
}


def period(value: int) -> str:
    return f"{value // 100}-{value % 100:02d}"


def count(number: int, word: str, words: str = "") -> str:
    return f"{number} {word if number == 1 else (words or word + 's')}"


def listing(items: list[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _months(periods: list[int]) -> str:
    listed = listing([calendar.month_name[p % 100] for p in periods])
    years = sorted({p // 100 for p in periods})
    return f"{listed} {years[0]}" if len(years) == 1 else listed


def _labels(result: Result) -> dict[str, str]:
    return {figure.measure: figure.label for figure in result.figures}


def _keys(keys: list[Key], labels: dict[str, str]) -> str:
    """Group (calculation, period, measure) keys: '2026-08 KPI01 Departed shipments (A, B)'."""
    grouped: dict[tuple[int, str], list[str]] = {}
    for name, p, measure in keys:
        grouped.setdefault((p, measure), []).append(name)
    return "; ".join(
        f"{period(p)} {measure} {labels[measure]} ({', '.join(sorted(names))})"
        for (p, measure), names in sorted(grouped.items())
    )


def _finding_counts(findings: list[Finding]) -> str:
    counts = Counter(finding.kind for finding in findings)
    return ", ".join(count(counts[kind], CHECKS[kind], PLURALS[kind]) for kind in CHECKS if counts[kind])


def verdict(result: Result) -> list[str]:
    total = len(result.figures)
    if result.releasable:
        return [
            "**Releasable.** The inputs pass every check, and both calculations reproduce all "
            f"{total} released figures."
        ]
    lines = ["**Not releasable.**", ""]
    errors = result.inputs.errors
    zeros = result.inputs.zeros
    if errors:
        text = f"- Input checks: {count(len(errors), 'finding')} ({_finding_counts(errors)})"
    else:
        text = "- Input checks: no findings"
    if zeros:
        text += f"; {count(len(zeros), 'valid zero')}, counted as 0"
    lines.append(text + ".")
    for name, run in result.runs.items():
        if run.failed:
            lines.append(f"- Calculation {NAMES[name]}: stops with `{run.error}`.")
        else:
            differ = sum(figure.state(name) == "differs" for figure in result.figures)
            lines.append(f"- Calculation {NAMES[name]}: {differ} of {total} figures differ from the release.")
    if not (result.deviations or result.failures):
        lines.append("- Explanation: no figure differs; the input findings must still be resolved.")
    elif result.explained:
        repairs = "the repair" if len(result.repairs) == 1 else "the repairs"
        again = "".join(f"calculation {name} runs again and " for name in result.failures)
        lines.append(
            f"- Explanation: complete. With {repairs} in section 3, {again}both calculations "
            f"reproduce all {total} released figures."
        )
    else:
        number = len({(p, measure) for _, p, measure in result.unexplained})
        figures = f"{count(number, 'figure')} {'differs' if number == 1 else 'differ'}"
        stops = "".join(f"; calculation {name} still stops" for name in result.unexplained_failures)
        if not result.repairs:
            lines.append(
                "- Explanation: none. No input finding has a repair that could explain the deviations "
                f"({figures}{stops}); see section 3."
            )
        else:
            lines.append(f"- Explanation: incomplete. After all repairs, {figures}{stops}; see section 3.")
    return lines


def summary(result: Result) -> str:
    """One line for a terminal: findings, both calculations, explanation, verdict."""
    total = len(result.figures)
    parts = [count(len(result.inputs.errors), "input finding")]
    for name, run in result.runs.items():
        if run.failed:
            parts.append(f"{name} stops")
        else:
            parts.append(f"{name} {sum(f.state(name) == 'match' for f in result.figures)}/{total}")
    if result.releasable:
        parts.append("releasable")
    else:
        parts.append("explained" if result.explained else "NOT EXPLAINED")
        parts.append("not releasable")
    return " · ".join(parts)


def _inputs(result: Result) -> list[str]:
    sources = result.inputs.sources
    rows = sum(source.rows for source in sources.values())
    lines = [
        "## 1. Input checks",
        "",
        f"The three reports read {count(len(sources), 'export')} with {rows:,} rows. Checked: duplicate "
        "keys, empty or unreadable numbers where a measure needs one, and the row counts and control "
        "totals that the control file (E07) announces for each export.",
        "",
    ]
    errors = result.inputs.errors
    if errors:
        lines += ["| Export | Lines | Check | Finding |", "|---|---|---|---|"]
        for finding in errors:
            where = ", ".join(map(str, finding.lines)) if finding.kind != "control" else "–"
            lines.append(f"| {finding.file} | {where} | {CHECKS[finding.kind]} | {finding.message} |")
    else:
        lines.append("No findings.")
    zeros = result.inputs.zeros
    lines.append("")
    if zeros:
        listed = "; ".join(
            f"{finding.file} line {finding.lines[0]} ({finding.message.split(':')[0]})" for finding in zeros
        )
        word = (
            "Valid zero, counted as 0 and not an error"
            if len(zeros) == 1
            else "Valid zeros, counted as 0 and not errors"
        )
        lines.append(f"{word}: {listed}.")
    else:
        lines.append("Valid zeros: none.")
    return lines + [""]


def _recalculation(result: Result) -> list[str]:
    total = len(result.figures)
    lines = [
        "## 2. Recalculation",
        "",
        "Both reference calculations of the kit ran unchanged on the data. A figure matches when, written "
        "to the decimals of the released figure, it equals the released figure.",
        "",
        "| Calculation | Result | Figures that match the release |",
        "|---|---|---|",
    ]
    for name, run in result.runs.items():
        if run.failed:
            lines.append(f"| {NAMES[name]} | stops: `{run.error}` | – |")
        else:
            matching = sum(figure.state(name) == "match" for figure in result.figures)
            lines.append(f"| {NAMES[name]} | ran | {matching} of {total} |")
    lines.append("")
    differing = [figure for figure in result.figures if any(state == "differs" for _, state in figure.status)]
    if not differing:
        ran = [NAMES[name] for name, run in result.runs.items() if not run.failed]
        lines.append("No figure differs from the release" + (f" in {' and '.join(ran)}." if ran else "."))
        return lines + [""]
    header = "| Report | Measure | Released | " + " | ".join(NAMES[name] for name in result.runs) + " |"
    lines += [header, "|---|---|---:|" + "---:|" * len(result.runs)]
    for figure in differing:
        cells = []
        for name in result.runs:
            text = calc.shown(figure.value(name), figure.released)
            cells.append(f"**{text}**" if figure.state(name) == "differs" else text)
        lines.append(
            f"| {period(figure.period)} | {figure.measure} {figure.label} | {figure.released} | "
            + " | ".join(cells)
            + " |"
        )
    return lines + [""]


def _effects(outcome: Outcome, labels: dict[str, str], total: int) -> list[str]:
    lines = []
    for name, matching in outcome.recovered.items():
        lines.append(
            f"- Calculation {NAMES[name]} runs again: {matching} of {total} figures match the release."
        )
    if outcome.restored:
        figures = len({(p, measure) for _, p, measure in outcome.restored})
        lines.append(
            f"- Brings {count(figures, 'figure')} back to the released value: "
            f"{_keys(outcome.restored, labels)}."
        )
    if outcome.resolved:
        fields = listing([finding.field for finding in outcome.resolved])
        lines.append(
            f"- Resolves {count(len(outcome.resolved), 'control mismatch', 'control mismatches')}: {fields}."
        )
    if not lines:
        lines.append("- Changes no figure and resolves no control mismatch.")
    return lines


def _explanation(result: Result) -> list[str]:
    total = len(result.figures)
    labels = _labels(result)
    lines = ["## 3. Explanation", ""]
    if not result.repairs:
        if result.deviations or result.failures:
            lines.append("No input finding has an automatic repair, so no deviation can be attributed.")
        else:
            lines.append("Nothing to explain.")
        unexplained = _open(result, labels)
        return lines + ([""] + unexplained if unexplained else []) + [""]
    alone = "The repair below was tried" if len(result.repairs) == 1 else "Each repair below was tried alone"
    lines += [
        f"{alone} on a copy of the data folder, and both calculations ran again. The data folder "
        "itself stays as it is.",
        "",
    ]
    for number, outcome in enumerate(result.outcomes, start=1):
        repair = outcome.repairs[0]
        finding = repair.finding
        lines += [
            f"**{number}. {finding.file}, line{'s' if len(finding.lines) > 1 else ''} "
            f"{listing([str(line) for line in finding.lines])}: {finding.message}.**",
            "",
            f"Repair tried: {repair.action}.",
            "",
        ]
        lines += _effects(outcome, labels, total) + [""]
    if result.combined is not None:
        lines += ["**All repairs together.**", ""] + _effects(result.combined, labels, total) + [""]
    lines += _open(result, labels)
    if result.inputs.zeros and result.explained:
        repairs = "the repair" if len(result.repairs) == 1 else "the repairs"
        if len(result.inputs.zeros) == 1:
            zero = "The valid zero stays in the data during"
            rest = "so the result above also shows that counting it as 0 changes no figure."
        else:
            zero = "The valid zeros stay in the data during"
            rest = "so the result above also shows that counting them as 0 changes no figure."
        lines += ["", f"{zero} {repairs}, {rest}"]
    return lines + [""]


def _open(result: Result, labels: dict[str, str]) -> list[str]:
    lines = []
    final = result.final
    if final is not None:
        if not (final.remaining or final.failing):
            repairs = "the repair" if len(result.repairs) == 1 else "all repairs together"
            lines.append(
                f"With {repairs}, both calculations reproduce all {len(result.figures)} released figures."
            )
        else:
            if final.failing:
                lines.append(
                    "Still stopping after the repairs: " + ", ".join(NAMES[n] for n in final.failing) + "."
                )
            if final.remaining:
                lines.append(f"Unexplained: {_keys(final.remaining, labels)}.")
    elif result.deviations:
        lines.append(f"Unexplained: {_keys(result.deviations, labels)}.")
    if result.failures and final is None:
        lines.append("Unexplained stop: " + ", ".join(NAMES[n] for n in result.failures) + ".")
    open_findings = result.open_findings
    if open_findings:
        listed = "; ".join(f"{finding.file}: {finding.message}" for finding in open_findings)
        lines.append(f"Input findings no repair accounts for: {listed}.")
    return lines


def markdown(
    result: Result, kit: Kit, *, data: str, reproduce: list[str], scenario: Scenario | None = None
) -> str:
    periods = sorted({figure.period for figure in result.figures})
    measures = len({figure.measure for figure in result.figures})
    lines = [f"# KPI reconciliation: {scenario.name}" if scenario else "# KPI reconciliation", ""]
    if scenario:
        lines += [scenario.summary, ""]
    lines += ["| | |", "|---|---|", f"| Data | {data} |"]
    if scenario and scenario.changes:
        lines.append(f"| Changed on purpose | {'<br>'.join(scenario.changes)} |")
    lines += [
        f"| Kit | Control Before Scale {EDITION} (commit {COMMIT[:7]}): M07 sample data, "
        f"{kit.verified_files} files verified against SHA256SUMS.txt |",
        f"| Reports | {_months(periods)}: {measures} measures each, {len(result.figures)} released figures |",
        "",
        "## Verdict",
        "",
    ]
    lines += verdict(result) + [""]
    lines += _inputs(result) + _recalculation(result) + _explanation(result)
    lines += ["## Reproduce", "", "```sh"] + reproduce + ["```", ""]
    return "\n".join(lines)
