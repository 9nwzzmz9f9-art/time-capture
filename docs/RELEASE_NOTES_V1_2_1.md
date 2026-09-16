# Time Capture v1.2.1 Beta - Release Notes

## Purpose

Version 1.2.1 is a small display patch for the **This Week** card.

## Main window

- Shows a Monday-through-Friday breakdown of logged hours for the current workweek.
- Keeps the weekly total at the bottom of the card.
- Does not add a weekly target or remaining-hours calculation.
- Previous-week and weekend activity are excluded from this card.

Example:

```text
This Week
Mon    8.0 h
Tue    8.5 h
Wed    7.5 h
Thu    8.0 h
Fri    7.5 h
Total 39.5 h
```

## Data and compatibility

- No SQLite schema change.
- Existing activities and pending intervals are preserved.
- Existing v1.2 behavior is otherwise unchanged.
