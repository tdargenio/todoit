# ToDo It

A planner and to-do app for Windows and Mac, with an optional phone app. It tracks recurring deadlines, daily tasks, notes and habits, and keeps them on your own computer.

**License:** [MIT](LICENSE). It is free to use, at work or at home, on any number of computers. The parts it is built on are listed in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

**Free from source:** running the app from this code has no trial and no payment. The versions in the Microsoft Store and Mac App Store have an optional subscription.

## Run it on Windows

You need Python 3.12.

```powershell
git clone https://github.com/tdargenio/todoit.git
cd todoit
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m todoit
```

To run the tests:

```powershell
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest
```

## For a security or privacy review

- **Where data is kept:** one SQLite file, `todoit.db`, in `%LOCALAPPDATA%\ToDoIt`, with copies of attached files and a log beside it. The database isn't encrypted by the app; it relies on the Windows account and disk encryption.
- **Network use:** none is needed. The app has no server, analytics, advertising or automatic updater of its own. Pages, fonts and icons are all bundled.
- **Optional features that connect to Microsoft,** each off until the person signs in:

| Feature | Connects to | Permission asked for |
|---|---|---|
| Replies on attached emails | `login.microsoftonline.com`, `graph.microsoft.com` | `Mail.Read`, `User.Read` |
| Daily summary email to yourself | the same | `Mail.Send`, asked for only when switched on |
| Outlook meetings next to tasks | the same | `Calendars.ReadBasic` (titles, times, places and organizers, never descriptions or attachments), asked for only when switched on |
| Phone sync, through the person's own OneDrive | the same, plus Microsoft's file storage | `Files.ReadWrite.AppFolder` (only the app's own folder), `User.Read` |

- **Phone sync copies work items too.** If company tasks shouldn't leave the computer, leave it off.
- **Meetings are never sent to the phone.** Meetings made into tasks or steps are, like any other task.
- **Sign-ins** are encrypted for the Windows user with DPAPI. On a Mac they are in the Keychain.
- **Outlook:** dragging an email in from classic Outlook asks the running Outlook app for that message.
- **Administrator rights:** not needed.

The full privacy policy is on the [support and privacy page](https://claude.ai/artifact/CyMsusiV5uMuJEngi8Cihf).

## What's in this repository

| Folder | What it is |
|---|---|
| `todoit/` | The app: `core/` is the logic and database, `ui/` is the page |
| `mac/` | The Mac app's window (Swift) around the same core and page |
| `mobile/` | The phone app (Expo, TypeScript) |
| `tests/` | Automated tests |
| `packaging/`, `store/` | Building and publishing to the stores |
| `docs/` | How it works inside |
| `todoit.py`, `todoit2.py` | The original app, kept for reference and not used |
