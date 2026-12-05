# CargoVault KPI Reconciliation

[![tests](https://github.com/philipp-gandolfi/cargovault-kpi-reconciliation/actions/workflows/tests.yml/badge.svg)](https://github.com/philipp-gandolfi/cargovault-kpi-reconciliation/actions/workflows/tests.yml)

**Recomputes a forwarder's twelve monthly CEO figures with two independent calculations, checks the exports behind them, and traces every figure that differs from the released report to the input line that causes it.**

Status: `alpha` · Python 3.11 to 3.13 · Runs module M07 of [Control Before Scale](https://github.com/philipp-gandolfi/control-before-scale) on model data

## Try it in five minutes

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/philipp-gandolfi/cargovault-kpi-reconciliation?quickstart=1)

**No install:** open a codespace, wait until the terminal is ready (about two minutes), then run `cargovault-reconcile run`. A codespace runs on the free monthly hours of your own GitHub account.

With [uv](https://docs.astral.sh/uv/), which also fetches a suitable Python if you do not have one:

```sh
git clone https://github.com/philipp-gandolfi/cargovault-kpi-reconciliation
cd cargovault-kpi-reconciliation
uv run cargovault-reconcile run                              # three scenarios, one line each
uv run cargovault-reconcile run --scenario missing-vs-zero   # one full report
```

With pip and Python 3.11 or later:

```sh
git clone https://github.com/philipp-gandolfi/cargovault-kpi-reconciliation
cd cargovault-kpi-reconciliation
python3 -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .
cargovault-reconcile run --scenario duplicate
```

The first run downloads Control Before Scale at one pinned commit and checks every file of module M07's sample data against the kit's published `SHA256SUMS.txt`. No account, no API key; pandas is the only package it installs. If you only want to look, the three reports are in [`examples/`](examples/).

## What you will see

```
clean            0 input findings · A 36/36 · B 36/36 · releasable
duplicate        4 input findings · A 34/36 · B 34/36 · explained · not releasable
missing-vs-zero  2 input findings · A stops · B 32/36 · explained · not releasable
```

The report for the third scenario, shortened. One revenue amount in the August finance export is empty, and a new line carries a genuine 0.00:

```
- Input checks: 2 findings (1 missing value, 1 control mismatch); 1 valid zero, counted as 0.
- Calculation A (pandas): stops with `ValueError: could not convert string to float: ''`.
- Calculation B (SQLite): 4 of 36 figures differ from the release.

| Report  | Measure                     | Released  | A (pandas) | B (SQLite) |
| 2026-08 | KPI02 Revenue               | 680965.89 | –          | 680268.72  |
| 2026-08 | KPI03 Gross profit          | 105875.17 | –          | 105178.00  |
| 2026-08 | KPI04 Gross margin          | 0.155478  | –          | 0.154612   |
| 2026-08 | KPI10 Top-10 customer share | 0.696164  | –          | 0.695853   |

Repair tried: fill AmountReport on line 11 with 697.17, the gap in ControlRevenueUSD.
- Calculation A (pandas) runs again: 36 of 36 figures match the release.
- Brings 4 figures back to the released value: 2026-08 KPI02 Revenue (B); ...
- Resolves 1 control mismatch: ControlRevenueUSD.
```

Full reports: [clean](examples/clean.md) · [duplicate](examples/duplicate.md) · [missing vs. zero](examples/missing-vs-zero.md)

## The problem

A monthly management report is only as good as the exports underneath it. Two calculations that agree on clean data can still both be wrong: when an export lists a shipment twice, both count it twice. When an amount field is empty, one calculation stops, and the other quietly reads the blank as zero and reports a smaller revenue with nothing to say why. A missing value and a real zero look alike in a spreadsheet; they must never be treated alike in a report.

Module M07 of Control Before Scale, Every Number Has a Home, defines twelve CEO measures for a forwarder, computes them twice with no shared code (pandas and SQLite) and requires both to agree with the released report. This tool adds what two agreeing calculations cannot show: whether the inputs were sound, and which line explains a figure that differs.

## What the tool does

1. **Inputs.** It reads the 18 exports the three monthly reports use, chosen by the selection rule of the reference calculations, and checks duplicate keys, empty or unreadable numbers where a measure needs one, and the row counts and control totals that each export set's control file announces. An empty amount is a missing value; a written 0 is a valid zero and is counted.
2. **Recalculation.** It runs both reference calculations of the kit unchanged and compares all 36 figures (12 measures, August to October 2026) with the released reports.
3. **Explanation.** Each input error that has an automatic repair is repaired alone in a copy of the data: a duplicate line is dropped, a missing amount is filled with the gap in its control total. Both calculations run again, and every deviation that closes is attributed to that error. A last run applies all repairs together. Whatever no repair closes is reported as unexplained, not guessed.
4. **Report.** The verdict, the findings by file and line, the figures that differ, the explanation and the commands that reproduce it, in Markdown.

## Check your own changes

```sh
cargovault-reconcile scenario clean --out data/mine        # the MODEL exports as a data folder
# change anything in data/mine/inbox_sequence, then:
cargovault-reconcile check data/mine --report report.md
```

`check` exits with 0 when the inputs pass every check and both calculations reproduce every released figure, 1 when they do not, and 2 when the kit or the folder cannot be read. `run` exits with 0 when every deviation in every scenario is explained. `--kit PATH` (or `CBS_PATH`) uses a local checkout of Control Before Scale instead of the download; it is accepted only if its M07 sample data is identical to the pinned commit.

## Run the tests

```sh
uv run python -m unittest -v
```

21 integration tests on the kit's MODEL data: both calculations reproduce all 36 released figures on clean data; a duplicate line and an empty amount are found, attributed and repaired; two errors in one month are told apart; text in an amount field is repaired from its control total; a changed departure date, which passes every input check, stays unexplained instead of getting an invented cause; the kit check refuses a changed or an extra sample file; and the example reports match the code. GitHub Actions runs the tests and the scenarios on Python 3.11, 3.12 and 3.13.

## Status: alpha

The reconciliation is tested end to end on the M07 MODEL data, with pandas 3.1, the version the kit's own reference check was produced with. Limits:

- It works on the M07 MODEL data and its released figures. It is not connected to a live export.
- The checks cover the six exports each report reads. Earlier daily snapshots, which the arrival measure (KPI07) reads for the first observed ETA, are not checked.
- Dates are not checked. A wrong date passes the input checks, and the deviation it causes is reported as unexplained.
- Repairs are hypotheses for attribution, not corrections: a dropped duplicate keeps the first line, and a missing amount is filled only when it is the one unreadable line of its control total.
- Nothing here has run in a live company environment.

## How this was built

Philipp Gandolfi set the question, the rules and the acceptance tests: both calculations must reproduce the release, a missing value is never a zero, and a deviation either has a cause in the data or stays open. AI coding assistants implemented Control Before Scale; this tool was implemented with Claude and accepted against its 21 tests. It runs the published reference calculations unchanged and verifies them before every run.

## License

You may run this tool locally to evaluate it: section 9 of the Gandolfi Insight company license, see [LICENSE.txt](LICENSE.txt) and [NOTICE.txt](NOTICE.txt). Any other use requires a written agreement with Gandolfi Insight.

## Fictional case

The data is MODEL data for a fictional forwarder, company code USMODEL, from the fictional Kinward Freight case of Control Before Scale. Every customer, shipment, invoice and amount is invented. The exports are synthetic files in the layout that the kit defines for exports from CargoWise; they contain nothing from any vendor documentation.

Not affiliated with or endorsed by WiseTech Global. CargoWise is a trademark of WiseTech Global.

## Contact

Philipp Gandolfi · [philipp.gandolfi@gmail.com](mailto:philipp.gandolfi@gmail.com) · [LinkedIn](https://www.linkedin.com/in/grinderxxi)
