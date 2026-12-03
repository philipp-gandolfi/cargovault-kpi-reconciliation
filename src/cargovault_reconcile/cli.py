"""Command line: reconcile the three scenarios, write one of them, or check a data folder."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from cargovault_reconcile import __version__
from cargovault_reconcile.data import SCENARIOS, make
from cargovault_reconcile.kit import COMMIT, EDITION, KitError, load
from cargovault_reconcile.reconcile import Result, reconcile
from cargovault_reconcile.report import markdown, summary

ORIGIN = "built from the kit's MODEL exports"


def parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--kit",
        metavar="PATH",
        help="use a local checkout of Control Before Scale instead of the download (or set CBS_PATH)",
    )
    main_parser = argparse.ArgumentParser(
        prog="cargovault-reconcile",
        description="Recompute a forwarder's monthly CEO figures with two independent calculations, "
        "compare them with the released report and trace every deviation to the input "
        "lines behind it. MODEL data only.",
    )
    main_parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = main_parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    run = commands.add_parser(
        "run", parents=[common], help="build the scenarios from the kit and reconcile each one"
    )
    run.add_argument(
        "--scenario",
        choices=SCENARIOS,
        help="one scenario, with its full report (default: all three, one line each)",
    )
    run.add_argument(
        "--report-dir", type=Path, metavar="DIR", help="also write each report to DIR/<scenario>.md"
    )
    scenario = commands.add_parser("scenario", parents=[common], help="write the data folder of a scenario")
    scenario.add_argument("name", choices=SCENARIOS)
    scenario.add_argument("--out", type=Path, required=True, metavar="DIR", help="folder to write (replaced)")
    check = commands.add_parser("check", parents=[common], help="reconcile a data folder against the release")
    check.add_argument(
        "data", type=Path, metavar="DIR", help="a folder with inbox_sequence/ and the lane map"
    )
    check.add_argument("--report", type=Path, metavar="FILE", help="write the report to FILE, print one line")
    commands.add_parser("kit", parents=[common], help="download the kit if needed and verify it")
    return main_parser


def _reconcile(kit, data: Path) -> Result:
    try:
        return reconcile(kit, data)
    except (OSError, KeyError, ValueError, StopIteration) as error:
        raise SystemExit(
            f"error: {data} does not have the layout of the kit's MODEL data "
            f"({type(error).__name__}: {error})"
        ) from error


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        kit = load(args.kit)
    except KitError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if args.command == "kit":
        print(f"Control Before Scale {EDITION}, commit {COMMIT[:7]} ({kit.source}): {kit.root}")
        print(f"M07 sample data: {kit.verified_files} files verified against SHA256SUMS.txt")
        return 0
    if args.command == "scenario":
        written = make(args.name, kit, args.out)
        print(f"Wrote scenario {written.name} to {args.out}")
        for change in written.changes:
            print(f"  {change}")
        print(f"Next: cargovault-reconcile check {args.out}")
        return 0
    if args.command == "check":
        if not (args.data / "inbox_sequence").is_dir():
            print(f"error: {args.data} has no inbox_sequence folder", file=sys.stderr)
            return 2
        result = _reconcile(kit, args.data)
        text = markdown(
            result, kit, data=f"`{args.data}`", reproduce=[f"cargovault-reconcile check {args.data}"]
        )
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(text, encoding="utf-8")
            print(f"{summary(result)} · report: {args.report}")
        else:
            print(text)
        return 0 if result.releasable else 1
    names = [args.scenario] if args.scenario else list(SCENARIOS)
    explained = True
    with tempfile.TemporaryDirectory(prefix="cargovault-") as folder:
        for name in names:
            data = Path(folder) / name
            built = make(name, kit, data)
            result = _reconcile(kit, data)
            explained = explained and result.explained
            text = markdown(
                result,
                kit,
                data=f"scenario `{name}`, {ORIGIN}",
                scenario=built,
                reproduce=[
                    f"cargovault-reconcile scenario {name} --out data/{name}",
                    f"cargovault-reconcile check data/{name}",
                ],
            )
            if args.report_dir:
                args.report_dir.mkdir(parents=True, exist_ok=True)
                (args.report_dir / f"{name}.md").write_text(text, encoding="utf-8")
            print(text if args.scenario else f"{name:<16} {summary(result)}")
    return 0 if explained else 1
