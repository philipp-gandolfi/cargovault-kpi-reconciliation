# KPI reconciliation: duplicate

The August shipment export lists one departed FCL house twice.

| | |
|---|---|
| Data | scenario `duplicate`, built from the kit's MODEL exports |
| Changed on purpose | CW_Shipments_PILOTUSMODEL_ASOF_20260904T110000Z.csv: line 172 (S2600519, 3 TEU) repeated as line 173 |
| Kit | Control Before Scale Edition 1.0 (commit 5518a32): M07 sample data, 222 files verified against SHA256SUMS.txt |
| Reports | August, September and October 2026: 12 measures each, 36 released figures |

## Verdict

**Not releasable.**

- Input checks: 4 findings (1 duplicate key, 3 control mismatches).
- Calculation A (pandas): 2 of 36 figures differ from the release.
- Calculation B (SQLite): 2 of 36 figures differ from the release.
- Explanation: complete. With the repair in section 3, both calculations reproduce all 36 released figures.

## 1. Input checks

The three reports read 18 exports with 6,430 rows. Checked: duplicate keys, empty or unreadable numbers where a measure needs one, and the row counts and control totals that the control file (E07) announces for each export.

| Export | Lines | Check | Finding |
|---|---|---|---|
| CW_Shipments_PILOTUSMODEL_ASOF_20260904T110000Z.csv | 172, 173 | duplicate key | ShipmentID S2600519 appears on 2 lines (identical) |
| CW_Shipments_PILOTUSMODEL_ASOF_20260904T110000Z.csv | – | control mismatch | ExpectedRows is 443, the export has 444 rows |
| CW_Shipments_PILOTUSMODEL_ASOF_20260904T110000Z.csv | – | control mismatch | ControlHouseCount is 443, the export has 444 rows |
| CW_Shipments_PILOTUSMODEL_ASOF_20260904T110000Z.csv | – | control mismatch | ControlFCLTEU is 554, the export adds up to 557 (gap -3) |

Valid zeros: none.

## 2. Recalculation

Both reference calculations of the kit ran unchanged on the data. A figure matches when, written to the decimals of the released figure, it equals the released figure.

| Calculation | Result | Figures that match the release |
|---|---|---|
| A (pandas) | ran | 34 of 36 |
| B (SQLite) | ran | 34 of 36 |

| Report | Measure | Released | A (pandas) | B (SQLite) |
|---|---|---:|---:|---:|
| 2026-08 | KPI01 Departed shipments | 143 | **144** | **144** |
| 2026-08 | KPI05 Ocean FCL TEU | 148 | **151** | **151** |

## 3. Explanation

The repair below was tried on a copy of the data folder, and both calculations ran again. The data folder itself stays as it is.

**1. CW_Shipments_PILOTUSMODEL_ASOF_20260904T110000Z.csv, lines 172 and 173: ShipmentID S2600519 appears on 2 lines (identical).**

Repair tried: remove line 173, keep line 172.

- Brings 2 figures back to the released value: 2026-08 KPI01 Departed shipments (A, B); 2026-08 KPI05 Ocean FCL TEU (A, B).
- Resolves 3 control mismatches: ExpectedRows, ControlHouseCount and ControlFCLTEU.

With the repair, both calculations reproduce all 36 released figures.

## Reproduce

```sh
cargovault-reconcile scenario duplicate --out data/duplicate
cargovault-reconcile check data/duplicate
```
