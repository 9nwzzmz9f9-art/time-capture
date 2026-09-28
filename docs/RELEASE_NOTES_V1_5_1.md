# Time Capture v1.5.1 Release Notes

## Same-day note reuse

Each selected project now uses an editable/searchable note dropdown. The dropdown contains unique nonblank notes already entered for that same project on the selected date, ordered most-recently-used first.

- Note history is project-specific.
- Repeated identical notes appear once.
- Manual/backfilled activity contributes to the same history.
- Users can still type any new note or leave the field blank.
- The existing strict blank-note continuation rule is unchanged.

## Simplified Excel export

Filtered and weekly exports now contain only:

1. **Consolidated Summary** — Day -> Project -> Note with time ranges, note hours, project subtotals, daily totals, and overall total hours.
2. **Raw Data** — individual activity rows with Date, Start, End, Project, Hours, Notes, and Source.

The Consolidated Summary reuses the existing deterministic continuation and consolidation engine. Raw notes are not rewritten.

The automatic full-history master export remains raw-only, now under the **Raw Data** sheet name and including Source for audit traceability.

## Compatibility

No database migration is required for v1.5.1. Existing automatic and manual activity rows remain unchanged.
