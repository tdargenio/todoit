# Feature parity: old ToDo It (todoit2.py) → v24

Rule: everything the old app did stays, rebuilt better. Nothing is dropped silently.

| Old app | What it did | v24 home | Status |
|---|---|---|---|
| **Tasks tab** (table) | Every task/filing: name, due date, comments, Tech POC, PPM POC, steps, status, frequency, start work date, completed date | **Tracker** (new master list view) | building |
| **Master List** | One row per recurring series: next due date, status, type, priority, frequency | **Tracker** (one row per series, next due shown) | building |
| Task details dialog: Basic info / Steps / Documents tabs | Edit everything, attach documents / folder link | Task panel with Details · Steps · Comments · History · Files tabs | building |
| Comments widget | Running, timestamped comment thread per task | Comments tab (thread, timestamps) | building |
| Status (Not started / In progress / Completed / Past due) | Workflow state per task | Status per occurrence, with a pill you can change from the table | building |
| Start work date + reminders 10/5/3/1 days before due | Lead time and advance warnings | Start-work date (lead days) + reminder offsets, non-blocking toasts, Notification center | building |
| Notifications tab | Log of reminders | Bell → Notification center | building |
| Past-due handling | Flag and carry overdue work | Overdue flag + daily rollover (fixed) | done |
| Recurrence (series_id copies) | Repeating tasks (duplicated rows → bug) | One row per series, computed occurrences | done |
| Completion history / task_history / progress_history | When each filing was done, on time or late | History tab + on-time rate per series | building |
| Weekly Plan + Pending bucket | Drag tasks onto days | Week board + Pending tray | done |
| Quick Tasks (daily reset at a set time) | Small daily repeats with alert time | Repeating "every day" tasks with a time + reminder | done (reminder: building) |
| Kanban board | Columns by state | Tracker "Board" toggle (columns by status) | building |
| Calendar | Month view | Calendar (month + day timeline) | done |
| Dashboard (charts) | Counts and charts | Today + Insights | done |
| Daily Recap | Summary of the day | Daily recap card on Today (yesterday's results) | building |
| Excel export (weekly plan + completion history) | Spreadsheet for work reporting | Export to Excel from Tracker (tracker + history sheets) | building |
| Notebook / notebook entries | Notes | Notes (paper pages, notebooks) | done |
| Scratch Pad | Quick jot space | Sticky notes on Notes | done |
| Themes (14) | Appearance | 22 themes (all 14 + 8 new) | done |
| Email completion notice (smtplib, placeholder password, never worked) | — | Dropped (never functional); revisit with AI/sync later | dropped on purpose |
| Login / users | Disabled in the shipped build | Not needed for a single-user local app | dropped on purpose |

## Added on request (2026-12-16)

| Feature | v24 | Status |
|---|---|---|
| Work and Personal in one app | Every item has an area; All / Work / Personal switch in the top bar filters every view, tracker and export | building |
| Reminders | In-app: due-date offsets (30/14/10/7/5/3/1/day-of) and timed reminders, toasts + Notification center | building |
| Sign in (account) | Seam only: `core/account.py` (LocalAccount today). Needs a hosted backend: later phase, together with iPhone sync | planned |
| Email: reminders by email, connect inbox | Seam only: `core/notify.py` Notifier protocol (InAppNotifier today; EmailNotifier later). Connecting a user's mailbox needs Microsoft/Google OAuth through the backend | planned |

## Tracker audit, round 2 (2026-12-17)

A line-by-line pass over the shipped `todoit.py` tracker. Everything it did is now in v24, rebuilt:

| Original | v24 |
|---|---|
| Steps shared by a series, checked off per instance | Same: one step list per series, check-offs per repeat (v2 wrongly shared check-offs; fixed in schema v3) |
| Standard steps dropdown (Gather Documents … Follow Up) | Step templates: one click adds Gather documents, Review, Prepare draft, Approval, Submit / file, Pay, Confirm, Follow up, Archive |
| (new, requested) Dated steps | Every step has a planned date (N days before due, repeats with the series; override one repeat). Planned steps appear on Today ("Work steps for today", late ones carried) and on the Week board |
| Type: Task / Filing | Task / Filing switch in the panel and add form; Filing tag and "Filings" filter |
| ⚡ Priority toggle, priority sorts first, orange name | Star in each row and the panel; priority sorts first; gold name; "Priority" filter |
| Tasks tab shows one week (start work ≤ week end, due ≥ week start), ← / → / This Week | Tracker "This week" filter with week arrows and Current/Past/Upcoming label |
| Due-on-weekend warning | Weekend icon on the due date with a tooltip |
| Frequencies incl. Biannual (every 2 years) | Added "Every 2 years"; start-work lead up to 3 months |
| Delete: only this instance / stop recurrence / all | Same three choices for repeating items |
| Comments: edit, delete, search | Edit (marked "edited"), delete, search when there are more than 3 |
| Folder link + document attach | Files tab: attach file, link folder, web links |
| Per-task notes | Sticky note per task/filing (yellow paper), also editable straight from the tracker row |
| Pomodoro focus timer (25/5/15, "Working on", count today) | Focus timer in the top bar, same rules, chime, survives restarts |
| Excel export | Adds Type, Priority, Steps done, Next step + planned date, Sticky note, and a Steps sheet |

Not carried over on purpose: the original's 50-years-of-rows recurrence (replaced by computed repeats), the past_due_tasks / progress_history / kanban tables (never used by the old UI), and the unreachable long-term reminders tab.
