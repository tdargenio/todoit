# ToDo It v24 — architecture and API contract

## Shape
```
AnalysistTODO/
  todoit/
    __main__.py          python -m todoit
    app.py               QApplication, window, QWebEngineView, single instance
    bridge.py            QObject exposed to JS via QWebChannel as "api"
    core/                pure Python, NO Qt imports, fully unit-tested
      paths.py           data dir: %LOCALAPPDATA%\ToDoIt (MSIX redirects it automatically)
      db.py              sqlite connection, schema, migrations (PRAGMA user_version)
      recurrence.py      rule -> occurrence dates
      service.py         Service: every operation the UI calls (see API)
      scheduler.py       daily/weekly jobs, idempotent, returns events (never blocks, never pops up)
      nlp.py             natural-language capture parsing
      learn.py           on-device learning: categorize, best hours, suggestions, insights
      licensing.py       Store trial/subscription status (winrt), dev fallback
    ai/provider.py       AI hook interface, disabled (NullProvider)
    ui/                  index.html, css/, js/, assets/ (fonts, icons) — the approved design
  tests/                 pytest, core only
  design/mockup_v24.html approved visual reference
```

## Data model (SQLite, `todoit.db`, all ids are uuid4 hex strings, timestamps ISO-8601 local)
- `settings(key TEXT PK, value TEXT)` — value is JSON.
- `items` — tasks.
  `id, title, notes DEFAULT '', category DEFAULT 'Focus', priority INT DEFAULT 0,`
  `date TEXT NULL` (planned day `YYYY-MM-DD`; NULL = Pending tray),
  `time TEXT NULL` (`HH:MM`, 24h), `duration_min INT NULL`,
  `rule TEXT NULL` (recurrence JSON, see below; NULL = one-off),
  `done_at TEXT NULL` (one-offs only), `in_inbox INT DEFAULT 0`,
  `steps TEXT DEFAULT '[]'` (JSON `[{"text":..,"done":bool}]`), `sort REAL DEFAULT 0`,
  `remind INT DEFAULT 0`, `created_at, updated_at, deleted_at NULL`.
- `completions(item_id, occ_date, done_at, PK(item_id, occ_date))` — completion of ONE occurrence of a recurring item.
- `overrides(item_id, occ_date, new_date NULL, new_time NULL, skipped INT DEFAULT 0, PK(item_id, occ_date))` — an occurrence dragged to another day or skipped.
- `habits(id, name, icon, category, created_at, archived INT DEFAULT 0, sort REAL)`; `habit_logs(habit_id, date, PK(habit_id,date))`.
- `notebooks(id, name, color, sort)`; `pages(id, notebook_id, title, lines JSON, paper, sort, created_at, updated_at)` (`lines` = `[{"text":..,"done":bool}]`); `stickies(id, text, color, sort)`.
- v2 (`user_version` 2) adds to `items`: `lead_days INT NULL` (start work = due − lead_days), `people TEXT '[]'` (`[{"role":"Tech POC","name":"Dana"}]`, free-text roles), `links TEXT '[]'` (`[{"label","target"}]`, file path / folder / URL), `tags TEXT '[]'`, `reminders TEXT '[]'` (day offsets before due, e.g. `[10,5,3,1]`), `status TEXT DEFAULT 'not_started'` (one-offs), `orig_date TEXT NULL` (first planned date before the rollover carried it), `area TEXT DEFAULT 'personal'` (`work|personal`).
- `occ_status(item_id, occ_date, status, updated_at, PK(item_id,occ_date))` — workflow status of one occurrence of a recurring item. Statuses: `not_started, in_progress, waiting, done`; `done` is always in sync with `completions` / `done_at` both ways. `past_due` is derived, never stored.
- `comments(id, item_id, occ_date NULL, text, created_at)`; `sent_reminders(item_id, occ_date, kind, sent_at, PK(...))` (`kind` = `offset:N` or `time`); `notifications(id INTEGER PK, text, icon, created_at, read INT, item_id)`.
- `activity(id INTEGER PK AUTOINCREMENT, item_id, action, ts, date, hour, weekday, category, planned_time NULL)` — event log the learner reads. Actions: `create, complete, uncomplete, move, delete`.

**Recurring items are ONE row.** Occurrences are computed, never copied. This makes the old duplication bug impossible by design.

Recurrence rule JSON: `{"freq":"daily|weekly|monthly|yearly","interval":1,"byweekday":[0-6, Mon=0],"bymonthday":[1-31],"until":"YYYY-MM-DD"|null}`. The anchor (dtstart) is the item's `date`. A monthly day 31 lands on the last day of short months.

## Scheduler (fixes the freeze and rollover bugs)
`Scheduler(service).tick(now) -> list[event]` is called when the app opens and then every 60 s by a short QTimer. No timer is ever set days ahead.
- **Daily job.** Runs once per calendar day (`settings.last_daily_run`): unfinished one-offs dated before today move to today. Their date changes in place and nothing is duplicated. Event: `{"type":"toast","icon":"ti-arrow-forward-up","text":"3 unfinished tasks moved to today"}` (only when the count is above 0).
- **Weekly job.** Runs once per ISO week (`settings.last_weekly_run`). It records last week's summary in `settings.week_summary` and emits a toast like `"New week. Last week you finished 23 tasks."`. Nothing needs clearing: the Week view is computed from dates.
- **Reminders** (every tick). Advance: for an item with `reminders`, an open occurrence due on/after today fires `{"type":"toast","icon":"ti-bell","text":"Due in 5 days: Quarterly filing","item_id":..}` once per (item, occurrence, offset) when today ≥ due − offset. Only the single most urgent unsent offset fires per occurrence (older offsets are marked sent), so opening the app late never floods. Never for done occurrences, nor for one-offs the rollover carried forward (they are overdue). Timed: `remind=1` + a time fires `"Now: Call Sam"` once at that time on the occurrence date, only within 60 minutes after it. Each fired reminder goes through the `Notifier` (default `InAppNotifier`: a `notifications` row + the toast event).
- Both jobs are idempotent. Running `tick` 100 times in a row gives the same database state as running it once.

## Bridge protocol
JS calls `api.call(method, jsonPayload)`, which returns a JSON string: `{"ok":true,"data":...}` or `{"ok":false,"error":"message"}`.
Python pushes events with the `api.event(json)` signal: `{"type":"toast"|"changed"|"license", ...}`. A `changed` event tells the UI to refetch the current view.

## API (Service methods; method name = key, payload = kwargs)
Occurrence object, used everywhere a task is shown:
`{"id","occ":"YYYY-MM-DD"|null,"title","category","area":"work|personal","time":"HH:MM"|null,"date":..|null,"done":bool,"status":"not_started|in_progress|waiting|done","recurring":bool,"rule":{rule JSON}|null,"rule_text":"Every Wednesday"|null,"steps":[..],"steps_done":int,"notes","priority","overdue":bool,"lead_days":int|null,"start_work":"YYYY-MM-DD"|null,"people":[{"role","name"}],"links":[{"label","target"}],"tags":[str],"reminders":[int days before due, desc],"remind":bool}`
`occ` is the original occurrence date of a recurring item (the key for complete/move); `date` is where it shows (differs when moved). One-offs have `occ:null`.

| method | payload | returns |
|---|---|---|
| `today` | `{date?}` | `{"date","greeting","items":[occ...] sorted by time (no time last),"left":int,"done":int,"pct":int,"pace_text":str}` |
| `week` | `{start?}` (Monday; default this week) | `{"start","days":[{"date","label":"MON","num":14,"is_today":bool,"items":[occ]}]×7,"pending":[occ]}` |
| `month` | `{year,month}` | `{"year","month","weeks":[[{"date","num","in_month":bool,"is_today":bool,"items":[occ]}]×7]}` (Sunday-first grid, 5 or 6 rows) |
| `day` | `{date}` | `{"date","items":[occ]}` |
| `parse` | `{text}` | `{"title","date","time","rule","category","remind","chips":[{"icon","label","kind":"repeat|date|time|category|remind"}]}` |
| `task.get` | `{id, occ?}` | occ, including all v2 fields |
| `task.create` (v2) | also `lead_days?, people?, links?, tags?, reminders?, status?, area?` | occ |
| `task.update` (v2) | `{id, fields:{..., lead_days, people, links, tags, reminders, status, area}, occ?}` | occ (`status` on a recurring item applies to `occ`, default the tracker's occurrence) |
| `tracker.list` | `{filter?:"all|due_soon|past_due|recurring|one_time|done", category?, q?, sort?:"due|title|status|start", area?}` | `[{"id","title","category","area","frequency","recurring","next_due","occ","start_work","status","people","priority","last_done","on_time_pct","comments","steps","steps_done","days_until","tags","links"}]`, one row per item; default sort past due first, then due |
| `tracker.set_status` | `{id, status, occ?}` | tracker row |
| `tracker.history` | `{id}` | `[{"occ","done_at","on_time":bool,"days_late":int}]` newest first |
| `comments.list` | `{id}` | `[{"id","text","created_at","occ"}]` oldest first |
| `comments.add` | `{id, text, occ?}` | comment |
| `comments.delete` | `{comment_id}` | `true` |
| `notifications.list` | `{}` | `[{"id","text","icon","created_at","read":bool,"item_id"}]` newest first, max 100 |
| `notifications.read_all` | `{}` | `int` marked read |
| `recap.daily` | `{date?, area?}` (default yesterday) | `{"date","done":[titles],"missed":[titles],"done_count","missed_count","text"}` |
| `export.excel` | `{path, area?}` | path written (`.xlsx` appended if missing). Sheets: Tracker, Completion history, This week |
| `account.status` | `{}` | `{"signed_in":false,"provider":"local","email":null}` |
| `task.create` | `{text}` or `{title,date?,time?,rule?,category?,notes?,steps?}` | occ |
| `task.update` | `{id, fields:{...}}` | occ |
| `task.complete` | `{id, occ?, done}` | occ |
| `task.move` | `{id, occ?, to}` (`to`=date or null for Pending) | occ |
| `task.delete` | `{id}` | `true` |
| `task.skip` | `{id, occ}` | `true` (skip one occurrence of a recurring item) |
| `inbox.list` | `{}` | `[{"id","title","category","suggestion":{"date","label","icon"}}]` |
| `inbox.add` | `{text}` | item |
| `inbox.accept` | `{id}` or `{all:true}` | `int` accepted |
| `habits.list` | `{}` | `[{"id","name","icon","category","week":[bool×7 Mon..Sun],"streak","pct30"}]` |
| `habits.toggle` | `{id,date?}` | habit |
| `habits.create` | `{name,icon?,category?}` | habit |
| `habits.delete` | `{id}` | `true` (archives the habit) |
| `notes.list` | `{}` | `{"notebooks":[{"id","name","color","count"}],"stickies":[..]}` |
| `notes.pages` | `{notebook_id}` | `[{"id","title","lines","paper"}]` |
| `notes.save_page` | `{id?,notebook_id,title,lines,paper?}` | page |
| `notes.delete_page` | `{id}` | `true` |
| `notes.save_notebook` | `{id?,name,color?}` | `{"id","name","color","count"}` |
| `stickies.save` | `{id?,text,color}` | sticky |
| `stickies.delete` | `{id}` | `true` |
| `insights` | `{}` | `{"completed","on_time_pct","best_day","longest_streak","heatmap":[int×182 oldest→newest],"hours":[int×24]}` |
| `suggestions` | `{}` | `[{"id","title","body","action":{"method","payload"},"basis"}]` (up to 2) |
| `settings.get` / `settings.set` | `{key}` / `{key,value}` | value |
| `search` | `{q}` | `{"tasks":[occ...] (title/notes, case-insensitive, not deleted, max 20; recurring items once with occ=null),"pages":[{"id","notebook_id","title"}] (title or line text, max 10)}` |
| `data.clear_samples` | `{}` | `int` removed (only what `seed()` created, tracked in `settings.seed_ids`) |
| Area filter | `today, week, month, day, tracker.list, search, insights, recap.daily, export.excel` accept `area: "work"|"personal"|"all"` (default all) | filtered result |
| `license.status` | `{}` | `{"state":"trial|active|expired|dev","days_left","price":"$4.99/month"}` |

## Seed data
On the very first run, after the old `dynamic_todo*.db` files are wiped, the app seeds a short getting-started set: 3 sample tasks that teach the app, 1 habit, and 1 notebook with a welcome page. The user can clear it.

## Deviations and clarifications (core implementation)
- **Additive column `items.rolled INT DEFAULT 0`.** Counts how many times the daily rollover moved a one-off; reset when the user moves/re-dates it. Needed so `on_time_pct` does not count rolled-over tasks as on time.
- **`activity.date`** = the item's planned (displayed) date at the time of the action; `hour`/`weekday` are those of `ts`.
- **Occ object** also carries `"rule"` (raw rule dict or null), as requested by the UI.
- **`parse`** also returns `"priority"` (0/1). `remind` is a bool. A repeat with no explicit date gets `date` = first occurrence on/after today. The date chip appears only when a date was typed. "next <weekday>" = first such day strictly after today; a bare weekday may be today. "at 1".."at 6" without am/pm means PM.
- **`task.create`**: with `{text}` and no date phrase the task lands on **today**; pass `"date": null` explicitly to put it in Pending. Unknown payload keys are ignored by `dispatch` for every method; missing required keys raise.
- **`task.move` of a recurring occurrence to `null` (Pending)** skips that occurrence and creates a one-off copy in Pending (returns the new one-off's occ). Moving an occurrence back to its own date removes the override.
- **`task.update` of a recurring item's `date`** moves the series start; a single-weekday weekly (or single-day monthly) rule follows the new date ("every Wednesday" re-dated to a Friday becomes "every Friday").
- **`month`** pads to at least 5 rows (Feb 2026 needs only 4).
- **`insights`**: `on_time_pct` and `best_day` are `null` when there is not enough data (no dated completions / fewer than 5 completions). The UI should show a dash.
- **`inbox.add`** returns the inbox entry shape (`{"id","title","category","suggestion"}`). A date typed at capture becomes the suggestion.
- **Scheduler events**: besides the toasts, the daily job emits `{"type":"changed"}` once per new day. With no tasks finished last week the weekly toast says "New week, fresh start." A clock that goes backwards runs nothing.
- **Licensing**: packaged + no active add-on + no Store trial falls back to the app's own 7-day trial from `settings.first_run` ("trial"/"expired", never "active"). Frozen but unpackaged builds report "dev" until the 7 days end, then "expired". `TODOIT_LICENSE_MOCK` is honoured only when neither packaged nor frozen.
- **Seed** creates 3 teaching tasks, 1 recurring example ("Plan tomorrow", daily 21:00), 1 habit, the "Personal" notebook with a Welcome page, and 2 stickies. Seed items are excluded from learning and from the "fresh start" pace text.
- **Startup helpers**: `paths.wipe_legacy(conn, search_dirs=None) -> list[str]`, `seed.seed(service) -> bool`, and `service.create_service(path=None, clock=None, wipe_legacy=True, seed_first_run=True) -> Service` (opens the DB, wipes legacy files once, seeds on first run).
- **v2 tracker notes.** `tracker.list` lists one-offs too: a one-off's `next_due` is its date even when done (so the Done filter shows dates); `null` only for Pending one-offs and ended series. Recurring `next_due` looks back at most 366 days for overdue occurrences. `due_soon` = open, 0..14 days ahead (past due has its own filter). `on_time_pct` is per item and `null` under 2 completions. `q` matches title, notes, tags and people.
- **Rollover and lateness.** The rollover now records `orig_date`; on-time and `days_late` are measured against it. A user move/re-date clears it.
- **Status vs done.** `task.create {status:"done"}` creates and completes (history recorded). Leaving `done` via a status change un-completes. Un-completing a one-off returns it to `not_started`.
- **Toast events** from reminders carry an extra `"item_id"`.
- **Recap**: `missed` = recurring occurrences of that day not done, plus one-offs planned for (or carried through) that day and not finished by its end. Days that are not over yet report no missed items.
- **Area detection** in `parse` is conservative: `work:` prefix, `for/at work`, `#work`, or words like client, filing, report, meeting, standup, quarterly, deadline, office, colleague. Otherwise `personal`. `parse` returns `"area"`.

## Future: accounts, sync, email
- **Accounts** (`todoit/core/account.py`): `Account` protocol (`signed_in()`, `user()`, `sign_in(**creds)`, `sign_out()`); the only implementation is `LocalAccount` (always local, signed out). `account.status` reports it. Real sign-in needs a hosted backend (auth + storage); none exists, and there is no network code in the core.
- **Sync** can be added without a schema rewrite: every row has a uuid4 hex id, `items` has `updated_at` and soft-delete tombstones (`deleted_at`), so a per-item last-writer-wins sync on `updated_at` is possible. Tables without `updated_at` (habit_logs, completions, overrides, occ_status, comments) would need it added in a later migration, or be synced as append-only/keyed sets.
- **Email / push** (`todoit/core/notify.py`): the scheduler sends every reminder through a `Notifier` (`send(notification) -> event|None`). `InAppNotifier` is the current behaviour; `MultiNotifier` fans out and swallows a failing channel, so an `EmailNotifier` or push notifier can be added later without touching the scheduler.
