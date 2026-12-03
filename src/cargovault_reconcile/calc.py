"""The kit's two reference calculations, run unchanged on a data folder, and the released figures.

Calculation A (pandas) and calculation B (SQLite) are imported from the verified kit as published;
this package does not copy or change them. A recomputed figure matches when, written to the
number of decimals of the released figure, it equals the released figure.
"""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cache
from pathlib import Path
from types import ModuleType

from cargovault_reconcile.kit import Kit

MEASURES = tuple(f"KPI{number:02d}" for number in range(1, 13))
CALCULATIONS = {"A": ("reference_kpis", "pandas"), "B": ("reference_sqlite", "SQLite")}

Value = float | int | None
Key = tuple[str, int, str]  # calculation, period, measure


@cache
def _import(path: str, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"cargovault_kit_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    writes_bytecode, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # keep the kit folder clean
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = writes_bytecode
    return module


def module(kit: Kit, calculation: str) -> ModuleType:
    name = CALCULATIONS[calculation][0]
    return _import(str(kit.sample / "generator" / f"{name}.py"), name)


@dataclass
class Run:
    calculation: str
    values: dict[tuple[int, str], Value] = field(default_factory=dict)
    error: str = ""

    @property
    def failed(self) -> bool:
        return bool(self.error)


def run(kit: Kit, calculation: str, data: Path) -> Run:
    """Run one reference calculation; a calculation that stops on bad input is a result too."""
    try:
        if calculation == "A":
            results = module(kit, "A").compute(data)
            values = {
                (period, kpi): results[period]["kpi"].get(kpi) for period in results for kpi in MEASURES
            }
        else:
            b = module(kit, "B")
            connection = b.build(data)
            try:
                values = {}
                for period in b.PERIODS:
                    figures = b.kpis(connection, period)
                    values.update({(period, kpi): figures.get(kpi) for kpi in MEASURES})
            finally:
                connection.close()
    except Exception as error:  # the reference code may raise anything on bad input
        return Run(calculation, error=f"{type(error).__name__}: {error}")
    return Run(calculation, values)


def matches(value: Value, released: str) -> bool:
    if released.strip() == "":
        return value is None
    if value is None:
        return False
    decimals = len(released.split(".", 1)[1]) if "." in released else 0
    return Decimal(f"{float(value):.{decimals}f}") == Decimal(released)


def shown(value: Value, released: str) -> str:
    """A recomputed value written like the released figure, or a dash if there is none."""
    if value is None:
        return "–"
    decimals = len(released.split(".", 1)[1]) if "." in released else 0
    return f"{float(value):.{decimals}f}"


@dataclass(frozen=True)
class Figure:
    period: int
    measure: str
    label: str
    released: str
    values: tuple[tuple[str, Value], ...]  # (calculation, value)
    status: tuple[tuple[str, str], ...]  # (calculation, "match" | "differs" | "failed")

    def value(self, calculation: str) -> Value:
        return dict(self.values)[calculation]

    def state(self, calculation: str) -> str:
        return dict(self.status)[calculation]


def compare(released: dict[tuple[int, str], tuple[str, str]], runs: dict[str, Run]) -> list[Figure]:
    figures = []
    for (period, measure), (text, label) in sorted(released.items()):
        values, status = [], []
        for name, result in runs.items():
            value = None if result.failed else result.values.get((period, measure))
            values.append((name, value))
            if result.failed:
                status.append((name, "failed"))
            else:
                status.append((name, "match" if matches(value, text) else "differs"))
        figures.append(Figure(period, measure, label, text, tuple(values), tuple(status)))
    return figures


def deviations(figures: list[Figure]) -> list[Key]:
    return [
        (name, figure.period, figure.measure)
        for figure in figures
        for name, state in figure.status
        if state == "differs"
    ]
