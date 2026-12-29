# TWP Spiff Tracker

Streamlit version of the `twp_spiff_tracker` notebook. Upload the carrier's
Spiff Dashboard report, read the dashboard, download the workbook.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

It opens at <http://localhost:8501>. Drop a `SpiffDashboardReport` into the
sidebar uploader — `.xls`, `.xlsx`, `.xlsm` or `.csv`, in either the original or
the Dec 2026 column layout. Everything else follows from that. Nothing is written
to disk — the report is held in memory and the workbook is produced as a download.

## Export formats

The carrier changed its export in Dec 2026. Both are read; `spiff_schema.py`
renames the new columns back to the names the audit uses, and the caption under
the title says which layout it found.

| Used as | Found in the new export as |
|---|---|
| `Rebate` | `Device Promo Rebate` |
| `Activation Order` | `Activation Order Number` |
| `Fee's Margin` | `Fees Margin` |
| `Carrier Name` | `Carrier` |
| `Wallet Funding Amount` | `Activation Wallet Funding Amount` |
| `BAN` | `Customer ID (BAN)` |
| `BIN` | `Commission Reference Number/BIN` |
| `POS Invoice` | `Activation Invoice` |
| `Activation Type` | `New/Add/or Upgrade` |
| `Activation Type 2` (branded/byop) | `Device Type` |

The branded/byop column is found by its **values**, not its name — the app scans
every column for `branded`/`byop` — so another rename there needs no code change.
For anything else, add the new spelling to `COLUMN_ALIASES` in `spiff_schema.py`.

`Sub Type` changed meaning rather than name. It used to be blank except for
`TWP`; it now names every row:

| Sub Type | Treated as |
|---|---|
| `Wireless Activation` | an ordinary activation, spiff-checked |
| `DeviceProtection` | the protection line item — what `TWP` was, excluded from the audit |
| `Upgrade Activation` | a device upgrade: no spiff expected |

## What it does

**Dashboard.** Five figures — rebate received, total spiff received, spiff
pending approvals, total activations, actual activations excluding TWP — plus the
table of IMEIs with spiff outstanding, each row carrying the month(s) missing and
the date each one fell due. The **User** selector in the sidebar re-scopes every
figure and table on the page.

**Export.** *Download Excel workbook* produces the same three-sheet file the
notebook built:

| Sheet | Contents |
|---|---|
| `Dashboard` | the five KPIs, one column per user |
| `Spiff Not Received` | the dashboard table, with autofilter and frozen headers |
| `Data` | the rows the Dashboard formulas read |

KPI cells are live Excel formulas (`SUMIFS`/`COUNTIF`/`ABS`) over the `Data`
sheet, so correcting a figure in `Data` updates them. openpyxl writes formulas
without cached values, so Excel, Sheets and LibreOffice compute them on open but
a quick-look preview may show those rows blank — untick **Live Excel formulas**
for plain numbers if you are emailing it to someone who will preview rather than
open it.

## The rules

Each spiff has its own due date measured from the **activation date**, not the
calendar month:

| Spiff | Due |
|---|---|
| 1st | activation date |
| 2nd | activation + 1 month + grace |
| 3rd | activation + 2 months + grace |
| 4th / 5th / 6th | activation + 3 / 4 / 5 months + grace |

So an 11/01/2026 activation is flagged for a missing 2nd spiff from 12/03/2026,
while an 11/04/2026 activation waits until 12/06/2026. The window rolls forward
on its own because it is measured against the **As of date**.

Three classification rules change what a row is expected to pay:

- **No rebate expected** on byop activations or on `Product Not Available`.
- **Upgrade devices** earn no monthly spiff and are never spiff-flagged. On the
  new export these are simply the rows whose `Sub Type` is `Upgrade Activation` —
  the carrier states it, so it is taken at its word. On an older export that
  leaves `Sub Type` blank, they are inferred the way they always were: a Samsung
  or Motorola SKU, branded, with a rebate that posted and no 1st Month Spiff. In
  that case a branded Samsung/Motorola row with **no** rebate is not an upgrade —
  it is flagged for the missing rebate and still checked for its spiff.
- **Schedule overrides** — `Samsung Galaxy Tab A11+` pays only the 1st and 4th
  Month Spiff. Such SKUs are never treated as upgrade devices, *including* when
  the carrier labels one `Upgrade Activation` — the override wins, because
  otherwise the label would wipe out spiff months the SKU does earn.

A row can fail both checks, in which case its issue reads
`Rebate + spiff not received`.

Money is summed then made positive, because this report records amounts received
in parentheses (negative). Money totals and *Total activations* include TWP line
items; *Actual activations* excludes them.

## Changing the rules

Everything lives in `AuditConfig` and the rule functions in `spiff_core.py`:

```python
upgrade_brands = ("samsung", "motorola")
no_rebate_skus = ("product not available",)
spiff_schedule_overrides = {"samsung galaxy tab a11+": (1, 4)}
```

Add a SKU with its own payout months by extending that last dict — the audit
blanks the due dates for every month not listed, so those months are never
expected and never flagged.

Grace periods, the as-of date and TWP handling are exposed in the sidebar rather
than hard-coded, so you can re-run a past cycle without editing anything.

## Layout

```
app.py              Streamlit UI only
spiff_schema.py     reads either export format, renames columns to one set
spiff_core.py       the audit: classification, due dates, flagging, KPIs
spiff_excel.py      builds the exported workbook, returns bytes
tests/              parity against the notebook, new-format checks, app smoke test
```

## Tests

`test_parity.py` runs the original notebook and this app's core over the same
report and compares them cell for cell — every classification column, the flagged
table, the per-user KPIs, and the exported workbook:

```bash
python tests/test_parity.py path/to/twp_spiff_tracker.ipynb path/to/report.xls
python tests/test_new_format.py [path/to/new_report.xlsx]
python tests/test_app.py path/to/report.xls
```

Run the first after changing any rule in `spiff_core.py` and it will tell you
whether you have drifted from the notebook. `test_new_format.py` checks the Dec
2026 layout — renames, `Sub Type` handling, and that a CSV gives byte-identical
results to the spreadsheet. With no argument it generates a stand-in report from
`make_new_format.py`; **pass a real export instead as soon as you have one**, as
the stand-in is built from the published header list, not from real data.

## Notes

- `.xls` reports need `xlrd`; `.xlsx`/`.xlsm` need `openpyxl`; `.csv` needs
  neither and is tried as UTF-8, then cp1252, then latin-1.
- **Rows nothing checks:** an `Upgrade Activation` of a non-Samsung/Motorola SKU
  expects no spiff (it is an upgrade) and no rebate (the rebate rule is limited
  to those brands), so it is audited by nothing. The Report analysis tab counts
  these as *Upgrades with no rebate expected*. If that number is not zero and
  those rows should be earning a rebate, widen `upgrade_brands` or make
  `rebate_expected()` key off `Sub Type` as well.
- The app validates the upload and names any missing columns rather than failing
  with a `KeyError`, so a wrong file gives a readable message.
- Results are cached per uploaded file and per settings combination, so changing
  the user selector is instant and only a settings change re-runs the audit.
