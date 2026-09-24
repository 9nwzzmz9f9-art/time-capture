# Weekly Timesheet Automation Handoff

## Objective

Time Capture records low-friction activity intervals throughout the workday. Beginning with v1.4, the application performs deterministic consolidation itself, so an LLM is no longer required simply to group repeated entries.

A downstream workflow can now be as simple as:

```text
Time Capture
    -> weekly Excel file
    -> OneDrive synced folder
    -> copy/use deterministic summary directly
```

Optional Power Automate / Copilot processing can still be added later for wording, formatting, or destination-specific automation.

## Weekly file

`Export This Week` creates a Monday-through-Friday workbook named predictably:

```text
TimeCapture_Week_YYYY-MM-DD_to_YYYY-MM-DD.xlsx
```

Regenerating the same week replaces that file rather than creating numbered copies.

If the Friday auto-export setting is enabled, Friday `Save & End Day` generates the weekly file after older pending intervals have been resolved.

## Workbook sheets

### `Time Capture Log`

The raw factual ledger. Columns remain:

| Column | Meaning |
|---|---|
| `Date` | Date the activity occurred |
| `Start` | Interval start time |
| `End` | Interval end time |
| `Project` | Selected project |
| `Hours` | Decimal hours allocated to this project row |
| `Notes` | Raw user-entered note; intentionally blank notes remain blank |

A time interval can be split across multiple projects. `Hours` is the authoritative allocation and should be preserved exactly.

Manual backfill entries appear in this same raw ledger and in both summary sheets. The internal `automatic` / `manual` source marker is intentionally not added to the six-column export format, so downstream workflows do not need to branch on entry origin.

### `Daily Summary`

Deterministic Date -> Project -> Note totals. It includes project-level and note-level hours after applying the strict continuation rule.

### `Detailed Summary`

The same deterministic note-level totals plus the underlying merged time ranges for audit/reference.

## Blank-note continuation rule

A blank note inherits the previous effective note only when the same project was present in the immediately preceding contiguous interval.

The chain is broken by a skipped/pending interval, a project switch, a time gap/pause, or a new calendar day. Time Capture never searches backward through older work to find a note.

## Optional AI use

If AI is used downstream, treat the `Daily Summary` and `Detailed Summary` sheets as already-authoritative grouping. AI should be limited to tasks such as:

- shortening or polishing wording;
- mapping summary text into a corporate timesheet format;
- creating a weekly accomplishments narrative;
- flagging unclear `(No note)` entries for review.

AI should not change the recorded hours or reassign activity between projects unless the user explicitly reviews and approves that change.
