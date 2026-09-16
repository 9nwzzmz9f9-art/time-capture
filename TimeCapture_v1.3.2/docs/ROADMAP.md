# Roadmap

The core Time Capture workflow is currently stable in daily use. Future work should remain incremental.

## Near term

### Downstream weekly timesheet automation

Use the predictable weekly `.xlsx` file written to a OneDrive-synced folder as the trigger/input for Power Automate, Copilot, or another AI workflow. The downstream process should consolidate Date -> Project -> Task while preserving the source `Hours` values exactly.

See `AUTOMATION_HANDOFF.md`.

### Small quality-of-life fixes

Only add UI/capture changes that solve recurring real-world friction. Keep the core app focused on activity capture.

## Later

### Proper Windows installer

Replace source/portable distribution with a signed per-user setup executable after the feature set is sufficiently stable.

### Interruption awareness

The architecture can later support conservative detection of meetings, screen sharing, locked workstations, or extended inactivity. Prefer prompting/suggesting a pause rather than silently altering time records.

## Explicit non-goals for the core app

- full project-management functionality;
- corporate timesheet submission;
- cloud database synchronization;
- embedded AI summarization;
- Outlook/Teams/calendar parsing in the core capture loop;
- utilization dashboards and analytics.

These capabilities belong downstream unless they materially improve reliable activity capture.

## Completed in v1.3.2

- Clickable reminder notifications that foreground the activity logger.
