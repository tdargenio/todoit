# 24.3.0: Outlook calendar (wording approved December 21, 2026; not published yet)

Order: 24.2.0 goes out first. Then this branch is merged, the privacy page is published
(update its effective date that day), and only then is 24.3.0 submitted. The privacy and README text is already in place
on this branch.

## Privacy page

**At a glance**, new row after "Microsoft 365 email linking":

| Outlook calendar | Optional, your choice |
|---|---|

**New section**, after "Microsoft 365 email (optional)":

> **Outlook calendar (optional)**
>
> You can choose to show your Outlook meetings next to your tasks. It is off until you turn it on in Settings and allow it on Microsoft's own page. Then:
>
> - **What is read:** meetings on your main calendar, from the last week of the previous month to about three months ahead: title, time, place, organizer, whether you've accepted, and the links to join or open the meeting. To-Do It asks Microsoft for basic calendar details only, so it can't read meeting descriptions or attachments.
> - **Where it goes:** straight from Microsoft to your computer, where a copy is kept with your tasks. We never receive it.
> - **What it never does:** change your calendar, answer invitations or contact anyone.
> - **Phone sync:** meetings are not copied to your phone. If you make a meeting into a task or a step, that task or step syncs like any other.
>
> To stop: turn off Outlook calendar in Settings. The copied meetings are deleted from your computer. Tasks and steps you made from them stay.

**Changes to this policy**, new first sentence:

> The Outlook calendar was added to this policy before its release.

## README on GitHub

New row in the table of optional features:

| Feature | Connects to | Permission asked for |
|---|---|---|
| Outlook meetings next to tasks | `login.microsoftonline.com`, `graph.microsoft.com` | `Calendars.ReadBasic` (titles, times, places and organizers, never descriptions or attachments), asked for only when switched on |

New line under "Phone sync copies work items too":

> - **Meetings are never sent to the phone.** Meetings made into tasks or steps are, like any other task.

## Store: what's new

```
- NEW Outlook calendar (optional): see your meetings on Today, Week and Calendar, right between your tasks
- NEW Smart links: when a meeting looks related to something you track, add it there as a step with one click, or make it its own task. If it moves in Outlook, it moves here too
- Today shows your longest free stretch, and "Plan my week" steers around days full of meetings
- Read-only and private: To-Do It never changes your calendar, and your meetings stay on your computer
```

## Before release

- In Microsoft Entra, add the delegated permission **Calendars.ReadBasic** to the ToDo It app (see `docs/M365_SETUP.md`, step 5), so company IT can approve it in one go.
- Try it with a real Outlook calendar, on Windows and on a Mac.
