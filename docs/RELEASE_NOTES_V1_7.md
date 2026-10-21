# Time Capture v1.7.0 — Project Tasks

## Overview

v1.7.0 adds lightweight project-specific task classification without turning Time Capture into a task-management system. The normal workflow remains fast:

`Project -> Task (when configured) -> Note -> Save`

Projects with no configured tasks behave exactly as before.

## Configure tasks

`ProjectList.xlsx` now supports a **Tasks** worksheet with two columns:

| Project | Task |
|---|---|
| Project A | Specifications |
| Project A | Project Management |
| Project B | Design Review |

Time Capture creates the blank Tasks worksheet for an existing project workbook on startup when the workbook is writable. Restart the app after editing the workbook so task choices are reloaded.

Duplicate Project/Task pairs are ignored case-insensitively and task order follows workbook row order.

## Logging behavior

When a selected project has task rows, a Task dropdown appears above that project's Note field and a task selection is required before Save. Taskless projects show no Task dropdown.

**Same as Last** restores the prior project, task, and effective note.

Same-day note suggestions are filtered by Project + Task.

## Continuation and consolidation

Blank-note continuation is task-aware: a blank note inherits only when the same Project + Task appears in the immediately preceding contiguous interval. Taskless projects preserve the original project-only rule.

Summaries and weekly exports now consolidate:

`Day -> Project -> Task -> Note`

Manual and automatic entries continue to consolidate together when the task, note, and chronology match.

## Database and export

Schema version increases from 3 to 4 with one additive column:

`activities.task TEXT NOT NULL DEFAULT ''`

Existing records are preserved with blank task values.

Raw Data columns are now:

`Date | Start | End | Project | Task | Hours | Notes | Source`

The Consolidated Summary adds a Task column and task subtotals while retaining project/day totals and audit time ranges.

## Validation

The v1.7.0 suite defines 58 tests, including project task workbook loading, schema migration, task-aware note history/continuation, manual entry, consolidation, export, and Qt task-dropdown behavior.
