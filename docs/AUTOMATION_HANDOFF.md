# Weekly Timesheet Automation Handoff

## Objective

Time Capture records low-friction activity intervals and performs deterministic consolidation itself. An LLM is no longer required simply to group repeated project/note entries.

A downstream workflow can be as simple as:

```text
Time Capture
    -> weekly Excel file
    -> OneDrive synced folder
    -> use Consolidated Summary directly
```

Optional Power Automate / Copilot processing can still be added later for destination-specific formatting or wording.

## Weekly file

`Export This Week` creates a Saturday-through-Friday workbook named predictably (Saturday date first, Friday date second):

```text
TimeCapture_Week_YYYY-MM-DD_to_YYYY-MM-DD.xlsx
```

Regenerating the same week replaces that file. If Friday auto-export is enabled, Friday `Save & End Day` creates it after older pending intervals are resolved; ending the day on Saturday or Sunday catches up on the week that just finished.

## Workbook sheets

### `Consolidated Summary`

The primary human-readable sheet, organized by:

```text
Day -> Project -> Task -> Effective Note
```

For each day it shows a prominent day-total header. The visible columns are `Project | Task | Hours | Note | Time Ranges`. Each project begins with a shaded project-total header row, named tasks receive subtotal/header rows, and note-level detail rows preserve exact-note consolidation, merged contiguous time ranges, and non-contiguous ranges on the same row. An overall period total is shown at the top.

Blank-note continuation is resolved deterministically before grouping: a blank inherits only when the same Project + Task was present in the immediately preceding contiguous interval. Projects without configured tasks use a blank task key, preserving the original project-only rule. No backward search is performed.

### `Raw Data`

The factual audit ledger:

| Column | Meaning |
|---|---|
| `Date` | Date the activity occurred |
| `Start` | Activity start time |
| `End` | Activity end time |
| `Project` | Selected project |
| `Task` | Optional project-specific task captured for the activity row |
| `Hours` | Decimal hours allocated to this project row |
| `Notes` | Raw user-entered note; intentional blanks remain blank |
| `Source` | `automatic` or `manual` |

A time interval can be split across projects. `Hours` is the authoritative allocation and should be preserved exactly.

## Optional AI use

If AI is used downstream, treat `Consolidated Summary` as the authoritative grouping and `Raw Data` as the audit source. AI should not alter recorded hours or reassign activity between projects without explicit user review.
