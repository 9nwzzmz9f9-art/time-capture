# Time Capture v1.7.4 — Open Export Folder After Manual Export

Manual exports now open the folder containing the newly created Excel workbook. This applies to **Export This Week** and **Export…** (filtered/date-range export), and to any explicit full-history export. File Explorer opens the folder so the exported workbook is readily accessible.

Automatic exports are not changed: the master workbook updated during capture and the Friday/deferred weekly exports do **not** pop open a File Explorer window. The folder is opened only after Excel export succeeds. If File Explorer fails to open, the workbook is still saved and the error is recorded in application logs.

No database migration, data model changes, or Excel layout changes are required.
