# KPI reconciliation: missing-vs-zero

The August finance export lost one revenue amount and carries one genuine zero-amount line.

| | |
|---|---|
| Data | scenario `missing-vs-zero`, built from the kit's MODEL exports |
| Changed on purpose | CW_Finance_PILOTUSMODEL_P202608_ASOF_20260904T111500Z.csv: line 11 (FL00003611) has empty amount fields, originally 697.17 USD<br>CW_Finance_PILOTUSMODEL_P202608_ASOF_20260904T111500Z.csv: line 610 (FL99999901) is a new revenue line of 0.00 USD, announced in CW_ExportControls_PILOTUSMODEL_ASOF_20260904T111500Z.csv (ExpectedRows + 1) |
| Kit | Control Before Scale Edition 1.0 (commit 90883d4): M07 sample data, 222 files verified against SHA256SUMS.txt |
| Reports | August, September and October 2026: 12 measures each, 36 released figures |

## Verdict

**Not releasable.**

- Input checks: 2 findings (1 missing value, 1 control mismatch); 1 valid zero, counted as 0.
- Calculation A (pandas): stops with `ValueError: could not convert string to float: ''`.
- Calculation B (SQLite): 4 of 36 figures differ from the release.
- Explanation: complete. With the repair in section 3, calculation A runs again and both calculations reproduce all 36 released figures.

## 1. Input checks

The three reports read 18 exports with 6,430 rows. Checked: duplicate keys, empty or unreadable numbers where a measure needs one, and the row counts and control totals that the control file (E07) announces for each export.

| Export | Lines | Check | Finding |
|---|---|---|---|
| CW_Finance_PILOTUSMODEL_P202608_ASOF_20260904T111500Z.csv | 11 | missing value | AmountReport is empty: a missing value, not a zero |
| CW_Finance_PILOTUSMODEL_P202608_ASOF_20260904T111500Z.csv | – | control mismatch | ControlRevenueUSD is 680965.89, the export adds up to 680268.72 (gap +697.17); line 11 has no readable AmountReport |

Valid zero, counted as 0 and not an error: CW_Finance_PILOTUSMODEL_P202608_ASOF_20260904T111500Z.csv line 610 (AmountReport is 0.00).

## 2. Recalculation

Both reference calculations of the kit ran unchanged on the data. A figure matches when, written to the decimals of the released figure, it equals the released figure.

| Calculation | Result | Figures that match the release |
|---|---|---|
| A (pandas) | stops: `ValueError: could not convert string to float: ''` | – |
| B (SQLite) | ran | 32 of 36 |

| Report | Measure | Released | A (pandas) | B (SQLite) |
|---|---|---:|---:|---:|
| 2026-08 | KPI02 Revenue | 680965.89 | – | **680268.72** |
| 2026-08 | KPI03 Gross profit | 105875.17 | – | **105178.00** |
| 2026-08 | KPI04 Gross margin | 0.155478 | – | **0.154612** |
| 2026-08 | KPI10 Top-10 customer share | 0.696164 | – | **0.695853** |

## 3. Explanation

The repair below was tried on a copy of the data folder, and both calculations ran again. The data folder itself stays as it is.

**1. CW_Finance_PILOTUSMODEL_P202608_ASOF_20260904T111500Z.csv, line 11: AmountReport is empty: a missing value, not a zero.**

Repair tried: fill AmountReport on line 11 with 697.17, the gap in ControlRevenueUSD.

- Calculation A (pandas) runs again: 36 of 36 figures match the release.
- Brings 4 figures back to the released value: 2026-08 KPI02 Revenue (B); 2026-08 KPI03 Gross profit (B); 2026-08 KPI04 Gross margin (B); 2026-08 KPI10 Top-10 customer share (B).
- Resolves 1 control mismatch: ControlRevenueUSD.

With the repair, both calculations reproduce all 36 released figures.

The valid zero stays in the data during the repair, so the result above also shows that counting it as 0 changes no figure.

## Reproduce

```sh
cargovault-reconcile scenario missing-vs-zero --out data/missing-vs-zero
cargovault-reconcile check data/missing-vs-zero
```
