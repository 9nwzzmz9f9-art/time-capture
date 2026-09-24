# Roadmap

The core Time Capture workflow is stable in daily use. Future work should remain incremental and driven by recurring friction.

## Near term

### Validate v1.5 manual backfill in real use

Use Add Time for missed pause/resume periods and verify that overlap warnings, per-project notes, weekly totals, and deterministic summaries behave naturally. Avoid expanding this into a general timesheet editor unless repeated use demonstrates a real need.

### Validate deterministic summaries

Continue comparing Daily Summary / Detailed Summary output against the prior LLM-assisted weekly workflow. Adjust only rules that repeatedly produce incorrect or inconvenient grouping.

## Later

### Proper Windows installer

Replace source/portable distribution with a signed per-user setup executable after the v1.5 feature set is stable.

### Optional downstream automation

The predictable weekly `.xlsx` file can still trigger Power Automate, Copilot, or another workflow for formatting, corporate timesheet transfer, or weekly accomplishments. Deterministic consolidation should remain the default for straightforward grouping.

### Conservative interruption awareness

The architecture can later support detection of meetings, screen sharing, locked workstations, or extended inactivity. Prefer suggesting a pause rather than silently changing recorded time.

## Explicit non-goals for the core app

- full project-management functionality;
- a general-purpose timesheet/calendar editor;
- corporate timesheet submission;
- cloud database synchronization;
- embedded semantic/LLM task inference;
- Outlook/Teams/calendar parsing in the core capture loop;
- utilization dashboards and analytics.

## Completed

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
