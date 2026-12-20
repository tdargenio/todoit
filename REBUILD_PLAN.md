# ToDo It — v24 Rebuild Plan ("your second brain")

Baseline: `todoit2.py` (newest, runs). Live Store build: `release/v23.0.3.0/` (from `todoit.py`).
Old versions and builds: `C:\Users\tdarg\ToDoIt_archive_2026-12-16` (outside OneDrive).

## Root causes found in the current code

| Symptom | Cause (todoit2.py) |
|---|---|
| Weekly reset popup repeats forever and the app freezes | `weekly_reset_timer` is a repeating `QTimer` set days ahead. Qt's default coarse timer may fire up to 5% early, which is hours on a multi-day interval. Each early fire runs the reset, shows a **modal** "Weekly reset complete!" popup, then reschedules for the same Sunday midnight with a shorter interval, so the popups stack (lines 4247, 4935–4958, 5171). |
| Completed recurring tasks don't fall off, so duplicates pile up | `weekly_reset` step 1 sets `completed = 0` on every recurring item, then step 2 looks for `completed = 1` rows to delete and never finds any (lines 5010–5035). Then `inject_weekly_recurring_tasks` adds the next instance next to the stale one. |
| Daily rollover moves the wrong day | The rollover runs at 00:00, so "today" is already the new day. It rolls the new day's tasks forward and leaves yesterday's unfinished ones stuck. The timer also repeats at the startup interval instead of every 24h (lines 4242, 4922, 6914). |
| Crash risk when installed | The database path is found by scanning every `%LOCALAPPDATA%\Packages` folder for "dott". If none matches, it falls back to the current folder, which is read-only in MSIX. Login code uses a different relative path. |
| Package is about 167 MB | pandas, PyPDF2, docx, bcrypt and requests are bundled for minor features. |

## The fix strategy: a scheduler with no long timers
One `Scheduler` ticks every 60 s, compares today against `last_daily_run` and `last_weekly_run` stored in the database, and runs each job **once**, idempotently, inside one transaction. It also runs on app start, so a closed laptop on Sunday still resets on Monday. It shows a single non-blocking toast, never a modal dialog.

## Architecture (Python + PySide6, multi-file)
```
todoit/
  app.py            entry point, single-instance, splash
  core/db.py        one connection, schema + migrations (schema_version), UUID ids + updated_at (sync-ready for iPhone)
  core/scheduler.py daily/weekly engine described above
  core/recurrence.py one rule engine (RRULE-style) instead of copying rows
  core/licensing.py Microsoft Store license: trial / subscribed / expired
  ml/               on-device personalization (below)
  ai/               provider interface, disabled. Turn it on later with a key and no UI rewrite.
  ui/theme.py       design tokens (color, radius, spacing, motion), light + dark
  ui/shell.py       frameless window, sidebar, command palette (Ctrl+K), toasts
  ui/views/         Today · Week · Calendar · Notes · Brain (inbox) · Insights · Settings
packaging/          PyInstaller spec + AppxManifest + makeappx/signtool script
tests/              scheduler and recurrence tests (the bugs above become regression tests)
```

## Product: "a second brain for anyone"
- **Capture anywhere:** a global hotkey opens a quick-capture bar. You type plain language ("pay rent every 1st") and it is parsed locally, no AI.
- **Today:** what matters now, overdue items handled gently, and a focus timer.
- **Week planner:** drag and drop, a Pending bucket, auto-rollover done right.
- **Calendar:** month, week and agenda views, with recurring items expanded live rather than stored as copies.
- **Notes:** paper-like sticky pages with a curled corner. Drag the corner to flip pages with an animated page turn. Notebooks, color themes, search.
- **Insights:** streaks, a completion heatmap, best hours.

## On-device machine learning (private, no cost)
Learned from each user's own history and stored locally:
- typical time-to-complete per task type, used to suggest which day to schedule it
- the user's productive hours, used to rank Today
- auto-tagging from task text (a small incremental Naive Bayes model)
- "you usually do X on Mondays" suggestions

## Monetization
- A $4.99/month subscription add-on with a 7-day free trial, checked through `Windows.Services.Store` (winrt).
- After the trial: read-only mode (data stays visible), with an Upgrade button.
- Confirm in Partner Center that the trial length and billing period are supported before setting up the add-on.

## Release
- Same Store identity (`tdargenio.dott`, publisher unchanged) and version **24.0.0.0**, so existing installs update in place.
- New database file `todoit.db`. On first run the old `dynamic_todo*.db` files in LocalState are deleted (your decision: wipe old data).
- Build is PyInstaller onedir, then a handwritten AppxManifest, then `makeappx`. The MSIX Packaging Tool conversion step is dropped.

## Phases
1. Foundation: db, scheduler, recurrence and tests (fixes the core bugs)
2. Design system and app shell
3. Today, Week and Calendar
4. Notes with page flip, and capture
5. Machine learning and Insights
6. Licensing and trial
7. Packaging and Store submission
