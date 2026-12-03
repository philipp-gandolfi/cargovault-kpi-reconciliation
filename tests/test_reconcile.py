"""Integration tests on the kit's MODEL data: clean, duplicate, missing versus zero, and beyond."""

from __future__ import annotations

import contextlib
import csv
import io
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from cargovault_reconcile import calc, cli, data, selection
from cargovault_reconcile.checks import check
from cargovault_reconcile.kit import COMMIT, SAMPLE, KitError, load, verify
from cargovault_reconcile.reconcile import reconcile
from cargovault_reconcile.report import markdown

KIT = load()
AUGUST = 202608
EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class Folder(unittest.TestCase):
    """A fresh data folder per test class, removed afterwards."""

    scenario = "clean"

    @classmethod
    def setUpClass(cls) -> None:
        cls._folder = tempfile.TemporaryDirectory(prefix="cargovault-test-")
        cls.data = Path(cls._folder.name) / "data"
        cls.built = data.make(cls.scenario, KIT, cls.data)
        cls.prepare(cls.data / "inbox_sequence")
        cls.result = reconcile(KIT, cls.data)

    @classmethod
    def prepare(cls, inbox: Path) -> None:
        """Further changes on top of the scenario."""

    @classmethod
    def tearDownClass(cls) -> None:
        cls._folder.cleanup()


def set_value(inbox: Path, name: str, line: int, column: str, value: str) -> None:
    def change(lines: list[str]) -> list[str]:
        lines = list(lines)
        data.set_field(lines, line, column, value)
        return lines

    data.edit_lines(inbox / name, change)


class KitIntegrity(unittest.TestCase):
    def test_the_sample_data_matches_the_pinned_checksums(self) -> None:
        self.assertEqual(KIT.commit, COMMIT)
        self.assertEqual(KIT.verified_files, 222)

    def test_a_changed_or_extra_sample_file_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "kit"
            shutil.copytree(KIT.root / SAMPLE, copy / SAMPLE)
            shutil.copy2(KIT.root / "SHA256SUMS.txt", copy / "SHA256SUMS.txt")
            extra = copy / SAMPLE / "inbox_sequence" / "Step_1_through_2026-09-04" / "extra.csv"
            extra.write_text("ShipmentID\r\n", encoding="utf-8")
            with self.assertRaises(KitError):
                verify(copy)
            extra.unlink()
            verify(copy)
            target = copy / SAMPLE / "expected_results" / "kpi_expected.csv"
            target.write_bytes(target.read_bytes().replace(b"680965.89", b"680965.90"))
            with self.assertRaises(KitError):
                verify(copy)

    def test_the_selection_rule_uses_the_periods_of_calculation_b(self) -> None:
        self.assertEqual(selection.PERIODS, calc.module(KIT, "B").PERIODS)


class Clean(Folder):
    def test_both_calculations_reproduce_all_36_released_figures(self) -> None:
        self.assertEqual(len(self.result.figures), 36)
        for figure in self.result.figures:
            with self.subTest(period=figure.period, measure=figure.measure):
                self.assertEqual(figure.state("A"), "match")
                self.assertEqual(figure.state("B"), "match")
        self.assertEqual(self.result.inputs.findings, [])
        self.assertTrue(self.result.releasable)

    def test_the_checks_read_the_exports_that_calculation_a_selects(self) -> None:
        sources = calc.module(KIT, "A").compute(self.data)
        picks = selection.select_sources(self.data / "inbox_sequence")
        for period, result in sources.items():
            self.assertEqual(picks[period], result["sources"])
        self.assertEqual(len(self.result.inputs.sources), 18)

    def test_line_numbers_are_physical_lines(self) -> None:
        for path in sorted((self.data / "inbox_sequence").glob("*.csv")):
            with path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.reader(handle))
            self.assertEqual(len(rows), path.read_bytes().count(b"\n"), path.name)

    def test_check_exits_0_for_a_releasable_folder(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["check", str(self.data)]), 0)


class Duplicate(Folder):
    scenario = "duplicate"

    def test_the_duplicate_line_and_its_control_mismatches_are_found(self) -> None:
        errors = self.result.inputs.errors
        duplicates = [finding for finding in errors if finding.kind == "duplicate"]
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(len(duplicates[0].lines), 2)
        self.assertIn("(identical)", duplicates[0].message)
        controls = {finding.field for finding in errors if finding.kind == "control"}
        self.assertEqual(controls, {"ExpectedRows", "ControlHouseCount", "ControlFCLTEU"})

    def test_both_calculations_count_the_house_twice(self) -> None:
        expected = {(name, AUGUST, kpi) for name in "AB" for kpi in ("KPI01", "KPI05")}
        self.assertEqual(set(self.result.deviations), expected)
        departed = next(f for f in self.result.figures if (f.period, f.measure) == (AUGUST, "KPI01"))
        self.assertEqual(departed.value("A"), int(departed.released) + 1)

    def test_removing_the_second_line_explains_every_deviation(self) -> None:
        self.assertEqual(len(self.result.repairs), 1)
        outcome = self.result.outcomes[0]
        self.assertEqual(set(outcome.restored), set(self.result.deviations))
        self.assertEqual(len(outcome.resolved), 3)
        self.assertTrue(self.result.explained)
        self.assertFalse(self.result.releasable)

    def test_the_scenario_keeps_the_line_endings_of_the_export(self) -> None:
        name = data.august_file(self.data / "inbox_sequence", "E01")
        raw = (self.data / "inbox_sequence" / name).read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))

    def test_check_exits_1_when_the_figures_are_not_releasable(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["check", str(self.data)]), 1)


class MissingVersusZero(Folder):
    scenario = "missing-vs-zero"

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        clean = Path(cls._folder.name) / "clean"
        data.make("clean", KIT, clean)
        name = data.august_file(clean / "inbox_sequence", "E02")
        line = cls.result.inputs.errors[0].lines[0]
        _, rows = data.read_rows(clean / "inbox_sequence" / name)
        cls.original = Decimal(rows[line - 2]["AmountReport"])

    def test_the_empty_amount_is_an_error_and_the_zero_is_not(self) -> None:
        kinds = [finding.kind for finding in self.result.inputs.errors]
        self.assertEqual(sorted(kinds), ["control", "missing"])
        self.assertEqual([finding.field for finding in self.result.inputs.zeros], ["AmountReport"])
        self.assertIn(data.ZERO_LINE_ID, self.built.changes[1])

    def test_calculation_a_stops_and_calculation_b_counts_the_gap_as_zero(self) -> None:
        self.assertIn("ValueError", self.result.runs["A"].error)
        self.assertEqual(
            {key for key in self.result.deviations},
            {("B", AUGUST, kpi) for kpi in ("KPI02", "KPI03", "KPI04", "KPI10")},
        )
        revenue = next(f for f in self.result.figures if (f.period, f.measure) == (AUGUST, "KPI02"))
        self.assertEqual(
            round(Decimal(str(revenue.value("B"))), 2), Decimal(revenue.released) - self.original
        )

    def test_the_control_total_implies_the_lost_amount(self) -> None:
        repair = self.result.repairs[0]
        self.assertEqual(repair.fill[2], format(self.original, "f"))
        outcome = self.result.outcomes[0]
        self.assertEqual(outcome.recovered, {"A": 36})
        self.assertEqual(set(outcome.restored), set(self.result.deviations))
        self.assertEqual(outcome.remaining, [])
        self.assertTrue(self.result.explained)


class TwoErrorsAtOnce(Folder):
    scenario = "duplicate"

    @classmethod
    def prepare(cls, inbox: Path) -> None:
        data._missing_vs_zero(inbox)

    def test_each_repair_closes_its_own_deviations_and_together_they_close_all(self) -> None:
        self.assertEqual(len(self.result.repairs), 2)
        by_kind = {outcome.repairs[0].finding.kind: outcome for outcome in self.result.outcomes}
        duplicate, missing = by_kind["duplicate"], by_kind["missing"]
        self.assertEqual({key[2] for key in duplicate.restored}, {"KPI01", "KPI05"})
        self.assertEqual({key[2] for key in missing.restored}, {"KPI02", "KPI03", "KPI04", "KPI10"})
        self.assertEqual(missing.recovered, {"A": 34})  # A runs again but still counts the duplicate
        self.assertEqual(self.result.combined.remaining, [])
        self.assertEqual(self.result.combined.recovered, {"A": 36})
        self.assertTrue(self.result.explained)


class UnexplainedDeviation(Folder):
    """A changed departure date passes every input check: the tool must not invent a cause."""

    @classmethod
    def prepare(cls, inbox: Path) -> None:
        name = data.august_file(inbox, "E01")
        _, rows = data.read_rows(inbox / name)
        index = next(
            i
            for i, row in enumerate(rows)
            if row["ATDLocalDate"].startswith("2026-08")
            and row["IsCancelled"] == "0"
            and row["Mode"] == "AIR"
        )
        set_value(inbox, name, index + 2, "ATDLocalDate", "2026-09-01")

    def test_the_deviation_stays_unexplained(self) -> None:
        self.assertEqual(self.result.inputs.findings, [])
        self.assertIn(("A", AUGUST, "KPI01"), self.result.deviations)
        self.assertIn(("B", AUGUST, "KPI01"), self.result.deviations)
        self.assertFalse(self.result.explained)
        self.assertEqual(self.result.unexplained, self.result.deviations)
        text = markdown(self.result, KIT, data="test", reproduce=[])
        self.assertIn("Unexplained:", text)


class UnreadableAmount(Folder):
    """Text in an amount field: A stops, B reads it as 0, the control total gives the amount back."""

    @classmethod
    def prepare(cls, inbox: Path) -> None:
        name = data.august_file(inbox, "E02")
        _, rows = data.read_rows(inbox / name)
        index = next(i for i, row in enumerate(rows) if row["LineClass"] == "DirectCost")
        cls.amount = rows[index]["AmountReport"]
        set_value(inbox, name, index + 2, "AmountReport", "n/a")

    def test_the_unreadable_amount_is_repaired_from_the_control_total(self) -> None:
        kinds = sorted(finding.kind for finding in self.result.inputs.errors)
        self.assertEqual(kinds, ["control", "invalid"])
        self.assertIn("ValueError", self.result.runs["A"].error)
        self.assertEqual({key[2] for key in self.result.deviations}, {"KPI03", "KPI04"})
        self.assertEqual(Decimal(self.result.repairs[0].fill[2]), Decimal(self.amount))
        self.assertTrue(self.result.explained)


class CommandLine(unittest.TestCase):
    def test_run_explains_all_three_scenarios_and_matches_the_examples(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = cli.main(["run", "--report-dir", folder])
            self.assertEqual(status, 0)
            lines = output.getvalue().splitlines()
            self.assertEqual([line.split()[0] for line in lines], list(data.SCENARIOS))
            self.assertTrue(lines[0].endswith("releasable"))
            for name in data.SCENARIOS:
                with self.subTest(example=name):
                    written = (Path(folder) / f"{name}.md").read_text(encoding="utf-8")
                    self.assertEqual(written, (EXAMPLES / f"{name}.md").read_text(encoding="utf-8"))

    def test_a_folder_without_exports_is_a_usage_error(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(["check", folder]), 2)

    def test_scenario_writes_a_folder_that_check_reads(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "dup"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["scenario", "duplicate", "--out", str(target)]), 0)
            self.assertEqual(len(check(target).errors), 4)


if __name__ == "__main__":
    unittest.main()
