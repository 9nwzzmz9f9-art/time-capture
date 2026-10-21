# Time Capture v1.7.1 — Main Window End Day

## Overview

v1.7.1 restores a manual **End Day** action to the compact main window. It reuses the existing controller End Day behavior; there is no new timing or database logic.

## Behavior

- **Active:** End Day captures any fully due intervals, closes the current partial interval, queues that partial interval for Pending Review, stops reminders, and returns to Idle.
- **Paused:** End Day returns the app to Idle without creating paused time.
- **Idle:** End Day is disabled.
- Existing older pending intervals remain pending.
- Friday automatic weekly export behavior remains unchanged and still waits for pending review when necessary.

## Validation

The regression suite adds a Qt test verifying the button state and signal behavior. No database migration is required.
