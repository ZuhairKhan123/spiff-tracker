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


