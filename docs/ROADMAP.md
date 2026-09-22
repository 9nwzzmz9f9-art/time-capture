# Roadmap

The core Time Capture workflow is stable in daily use. Future work should remain incremental.

## Near term

### Validate deterministic summaries in real use

Use v1.4 for several weeks and compare Daily Summary / Detailed Summary output against the prior LLM-assisted weekly workflow. Adjust only rules that repeatedly produce incorrect or inconvenient grouping.

### Small quality-of-life fixes

Only add UI/capture changes that solve recurring real-world friction. Keep the core app focused on activity capture.

## Later

### Optional downstream automation

The predictable weekly `.xlsx` file can still trigger Power Automate, Copilot, or another workflow for formatting, corporate timesheet transfer, or weekly accomplishments. v1.4 removes the need for AI solely to consolidate Date -> Project -> Note.

### Proper Windows installer

Replace source/portable distribution with a signed per-user setup executable after the feature set is sufficiently stable.

### Interruption awareness

The architecture can later support conservative detection of meetings, screen sharing, locked workstations, or extended inactivity. Prefer prompting/suggesting a pause rather than silently altering time records.

## Explicit non-goals for the core app

- full project-management functionality;
- corporate timesheet submission;
- cloud database synchronization;
- embedded semantic/LLM task inference;
- Outlook/Teams/calendar parsing in the core capture loop;
- utilization dashboards and analytics.

## Completed in v1.4.0

- Per-project note fields for multi-project intervals.
- Strict blank-note continuation.
- Deterministic Date -> Project -> Note consolidation.
- Daily and Detailed / Audit summary views.
- Summary worksheets in weekly and filtered Excel exports.
