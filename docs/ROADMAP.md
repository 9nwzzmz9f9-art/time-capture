# Roadmap

The core Time Capture workflow is stable in daily use. Future work should remain incremental and driven by recurring friction.

## Near term

### Validate v1.7 project tasks in real use

Use the project-specific Task dropdown for normal capture and Add Time. Confirm the task list remains low-friction, task-specific note suggestions stay useful, and the Day -> Project -> Task -> Note summary matches the way time is ultimately entered.

### Validate deterministic summaries

Continue validating the Consolidated Summary against real timesheet entry. Adjust deterministic grouping only when repeated real-world use exposes a clear issue.

## Later

### Proper Windows installer

Replace source/portable distribution with a signed per-user setup executable after the current feature set is stable.

### Optional downstream automation

The predictable weekly `.xlsx` file can still trigger Power Automate, Copilot, or another workflow for formatting, corporate timesheet transfer, or weekly accomplishments. Deterministic consolidation should remain the default for straightforward grouping.

### Conservative interruption awareness

The architecture can later support detection of meetings, screen sharing, locked workstations, or extended inactivity. Prefer suggesting a pause rather than silently changing recorded time.

## Explicit non-goals for the core app

- full project-management functionality;
- task due dates, statuses, assignments, priorities, or subtasks;
- a general-purpose timesheet/calendar editor;
- corporate timesheet submission;
- cloud database synchronization;
- embedded semantic/LLM task inference;
- Outlook/Teams/calendar parsing in the core capture loop;
- utilization dashboards and analytics.

## Completed

### v1.7.1

- Added a manual End Day button to the main control window.
- Reused the existing safe End Day behavior for partial intervals and Friday exports.
- No database migration or scheduler change.

### v1.7.0

- Project-specific task choices from the `Tasks` worksheet in `ProjectList.xlsx`.
- Optional Task dropdown shown only when a project has configured tasks.
- Same as Last restores Project + Task + Note.
- Task-specific same-day note reuse and task-aware continuation.
- Day -> Project -> Task -> Note consolidation and export.
- Schema version 4 with backward-compatible blank tasks for historical activity.

### v1.6.1

- Incremental project-selection UI updates to eliminate note-pane rebuild lag.

### v1.5.0

- Manual Add Time/backfill with date/start/end.
- Multi-project manual entry with per-project notes.
- Overlap warning requiring explicit confirmation.
- `automatic` / `manual` source traceability.
- Manual entries integrated into totals, summaries, and exports without shifting the fixed schedule.

### v1.4.0

- Per-project note fields for multi-project intervals.
- Strict blank-note continuation.
- Deterministic Date -> Project -> Note consolidation.
- Daily and Detailed / Audit summary views.
- Summary worksheets in weekly and filtered Excel exports.
### v1.7.2

- Reformat Consolidated Summary for faster timesheet transfer: Project -> Task -> Hours on the left, Note and Time Ranges on the right.
- Use day-total headers and shaded project-total header rows.
- Preserve Raw Data and all deterministic consolidation rules.

