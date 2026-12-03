# KPI reconciliation: clean

The MODEL exports for August to October 2026, unchanged.

| | |
|---|---|
| Data | scenario `clean`, built from the kit's MODEL exports |
| Kit | Control Before Scale Edition 1.0 (commit 90883d4): M07 sample data, 222 files verified against SHA256SUMS.txt |
| Reports | August, September and October 2026: 12 measures each, 36 released figures |

## Verdict

**Releasable.** The inputs pass every check, and both calculations reproduce all 36 released figures.

## 1. Input checks

The three reports read 18 exports with 6,429 rows. Checked: duplicate keys, empty or unreadable numbers where a measure needs one, and the row counts and control totals that the control file (E07) announces for each export.

No findings.

Valid zeros: none.

## 2. Recalculation

Both reference calculations of the kit ran unchanged on the data. A figure matches when, written to the decimals of the released figure, it equals the released figure.

| Calculation | Result | Figures that match the release |
|---|---|---|
| A (pandas) | ran | 36 of 36 |
| B (SQLite) | ran | 36 of 36 |

No figure differs from the release in A (pandas) and B (SQLite).

## 3. Explanation

Nothing to explain.

## Reproduce

```sh
cargovault-reconcile scenario clean --out data/clean
cargovault-reconcile check data/clean
```
