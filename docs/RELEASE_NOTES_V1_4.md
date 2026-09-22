# Time Capture v1.4.0 - Per-Project Notes and Deterministic Summaries

Version 1.4 improves the usefulness of captured activity data without adding a separate Task field or increasing the normal logging workflow more than necessary.

## Per-project notes

When one project is selected, the reminder still presents one simple optional note field. When multiple projects are selected, each selected project gets its own compact note field. The interval allocation remains split evenly among selected projects.

**Same as Last** restores the prior project selection and the effective note for each project so the text can be edited quickly.

## Strict blank-note continuation

Raw blank notes remain blank in SQLite and in the raw Excel sheet. Consolidated views resolve a blank note only when the same project was present in the immediately preceding contiguous interval.

Continuation is broken by:

- a skipped or pending interval;
- a different project occupying the preceding interval;
- a gap in time, including a pause;
- a change of calendar day.

The resolver never searches backward for an older note.

## Deterministic consolidation

The new consolidation engine groups resolved entries by:

`Date -> Project -> Note`

Allocated minutes are summed from the stored `duration_minutes` values. Directly contiguous ranges are merged for audit display, while repeated work later in the day remains a separate time range under the same daily total.

## Summary views

The main window now includes **Weekly Summary**, which opens:

- **Daily Summary** - project totals with note-level subtotals;
- **Detailed / Audit** - note-level totals plus the underlying time ranges.

The current view can be copied to the clipboard.

## Excel exports

The full-history master `TimeCaptureLog.xlsx` remains a raw-only ledger.

Weekly and manually filtered exports now contain:

1. `Time Capture Log` - unchanged raw rows;
2. `Daily Summary` - deterministic project/note totals;
3. `Detailed Summary` - deterministic totals plus time ranges.

## Compatibility

No database schema migration is required. Existing records remain untouched. Older records without `interval_id` use a conservative continuation rule: only directly contiguous observed legacy intervals can continue a blank note.
