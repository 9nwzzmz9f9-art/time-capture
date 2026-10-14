# Time Capture v1.6.1 — Project Selection Performance

This is a focused performance patch for the v1.6 logging-prompt redesign.

## Fix

In v1.6.0, every project checkbox change rebuilt the complete Notes pane. That recreated all selected-project combo boxes, completers, and same-day note chips on each click and could make project selection feel delayed as the prompt accumulated more UI content.

v1.6.1 updates project selection incrementally: checking a project creates only that project's note block, and unchecking it removes only that block. Other selected-project note controls remain in place.

## Unchanged

- Fixed capture schedule and pending queue
- Per-project notes and same-day note history
- Manual Add Time
- Blank-note continuation and consolidation
- Excel exports and weekly automation
- Database schema and existing data
