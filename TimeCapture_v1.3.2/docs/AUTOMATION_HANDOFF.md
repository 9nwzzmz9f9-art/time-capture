# Weekly Timesheet Automation Handoff

## Objective

Time Capture records low-friction activity intervals throughout the workday. The intended downstream workflow is:

```text
Time Capture
    -> weekly Excel file
    -> OneDrive synced folder
    -> Power Automate / Copilot / other automation
    -> consolidated weekly timesheet notes
```

Time Capture itself should remain the factual activity ledger. AI should be used downstream for consolidation, categorization, and wording rather than changing recorded hours.

## Weekly file

`Export This Week` creates a Monday-through-Friday workbook named predictably:

```text
TimeCapture_Week_YYYY-MM-DD_to_YYYY-MM-DD.xlsx
```

Regenerating the same week replaces that file rather than creating numbered copies.

If the Friday auto-export setting is enabled, Friday `Save & End Day` generates the weekly file after older pending intervals have been resolved. This avoids triggering an automation on an incomplete workweek.

## Workbook format

Worksheet name:

```text
Time Capture Log
```

Columns:

| Column | Meaning |
|---|---|
| `Date` | Date the activity occurred |
| `Start` | Interval start time |
| `End` | Interval end time |
| `Project` | Selected project |
| `Hours` | Decimal hours allocated to this project row |
| `Notes` | User-entered description |

Important: a time interval can be split across multiple projects. The `Hours` column is the authoritative allocation and should be preserved exactly during downstream processing.

## Desired AI transformation

Raw activity rows should be summarized by:

1. Day
2. Project
3. Logical task/activity based primarily on Notes
4. Total hours

The output should also retain source time intervals somewhere for quick audit/reference.

Example concept:

```text
MONDAY

Project A - 1.5 hr
- Report revisions - 1.0 hr
- Figure updates - 0.5 hr

Project B - 0.5 hr
- Client call - 0.5 hr
```

## Processing rules

- Preserve the sum of source `Hours` exactly.
- Do not infer hours from Start/End when a row's Hours value is available.
- Do not invent work unsupported by the workbook.
- Use Notes as the primary basis for task grouping.
- Blank or imperfect Notes are acceptable; keep ambiguous work unclassified rather than fabricating detail.
- Similar consecutive descriptions may be consolidated when the meaning is clear.
- Organize the final response for quick review and copying into a corporate timesheet, not for analytics.
