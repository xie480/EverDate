# EverDate · A private anniversary planner

[简体中文](README.md) · **English**　｜　[Quick start](#quick-start) · [Reminders](#reminders-and-dots) · [Exchange](#exchange-with-giftmuse) · [Calendar](#google-calendar) · [Verification](#verification-and-recovery)

Meet on January 1, 2026 and count that date as day one. Day 100 falls on April 10. A week before the first anniversary, EverDate can surface a preparation reminder. Mark that anniversary ready to silence the remaining reminders for that occurrence.

EverDate is a single-user Python CLI with an optional [agent guide](SKILL.md). Local queries, preparation and planning work offline. There is no background service, automatic delivery, or hosted deployment.

## Quick start

Run from the repository root with Python 3.11+ and pip. Use a new private directory outside the checkout, accessible only to you. These PowerShell examples use synthetic files. On Unix, use `python3 -m venv`, the interpreter under `bin/python`, and a directory with mode 700.

```powershell
$homeED = 'D:\Codex\EverDate-demo'
New-Item -ItemType Directory -Path $homeED -ErrorAction Stop
$env:TEMP = $env:TMP = $homeED
$env:PYTHONUTF8 = '1'
python -m venv "$homeED\venv"
$py = "$homeED\venv\Scripts\python.exe"
& $py -m pip install --no-cache-dir -r requirements.txt
Copy-Item tests\fixtures\*.json $homeED
$db = "$homeED\demo.sqlite"
& $py -m everdate --db $db save "$homeED\event.json"
& $py -m everdate --db $db list 2026-01-01 2027-12-31
$row = (& $py -m everdate --db $db due --at 2026-12-24T16:00:00Z | ConvertFrom-Json)[0]
& $py -m everdate --db $db plan $row.key $row.date "$homeED\plan.json" --confirm
& $py -m everdate --db $db prepare $row.key $row.date ready --confirm
& $py -m everdate --db $db due --at 2026-12-24T16:00:00Z
```

In Shanghai the preview falls on December 25, seven days before the anniversary. The plan suggests a photo walk at 15:00 and an indoor album project as backup. The final preview returns `[]`. Use a fresh directory for each demo. Commands return UTF-8 JSON on success and a nonzero status on failure. See `--help` for syntax. Input, database, export and credential paths must be absolute and outside this project.

### Dates and changes

[Event fixture](tests/fixtures/event.json) requires a stable id, title, type, date and IANA timezone. The type is free text, such as birthday, wedding, dating, met or other.

| Optional field | Meaning |
| --- | --- |
| calendar, leap | solar and false by default. For a Chinese lunar leap month set lunar and true. Lunar 2023-02-01 in the leap month is March 22. Years without that month or day are skipped |
| repeat | yearly by default, or once. February 29 becomes February 28 in common years. Anniversary numbers use calendar year differences |
| milestones | false by default. Adds days 100, 520 and 1000, counting the converted start date as day one. Independent of repeat |
| importance, leads | high, normal (default) or low for caller prioritization. Default offsets [30,7,3,1,0] in local days. Use unique integers from 0 to 365, or [] for silence |

Use strict YYYY-MM-DD. Input years and visible Gregorian dates span 1901–2099. Query endpoints are inclusive with at most 1830 days between them. Lunar conversion follows lunar_python. The event timezone determines today's date. System IANA data takes precedence over tzdata.

Check `events` for revisions. Edit the complete private input and use `save <file> --revision 1`. Stale edits fail. Rescheduling invalidates old occurrence keys. Use `cancel garden 2 --confirm` to cancel the whole series at revision 2. Saving again with the latest revision restores it. Reapprove or withdraw published edits before syncing. Cancellation needs a sync to remove Google copies.

### Planning for two

After confirmation, run plan with a [planning file](tests/fixtures/plan.json). Supply same-day ranges with UTC offsets, one currency, a whole-number budget and costs, and durations in minutes. The first two candidates that fit the overlap and budget become alternatives. An empty common array indicates no overlap. Missing information appears as 未知 (unknown). Without both schedules or a budget the ideas are provisional. Sources are user-supplied evidence. The CLI does not verify opening hours, prices or weather online, or make reservations.

## Reminders and Dots

| Command | Contract |
| --- | --- |
| list START END | Occurrence key, date, timezone, importance and prepared state |
| due [--at OFFSET_TIMESTAMP] | Preview unclaimed reminders without consuming them |
| claim --confirm | Atomically claim reminders at the real current time, returning lead and delivery_id |
| prepare KEY DATE ready or pending, with --confirm | Mute or resume remaining reminders for this occurrence |

For access while the PC is off, separately authorize Dots to run this CLI on an always-on private host with persistent local storage. Stop all writers before migration and designate one database owner. Avoid concurrent access through synchronized folders. Example query: `python -m everdate --db /private/everdate/state.sqlite due`. An authorized runner can claim, deduplicate by delivery_id and recheck the current occurrence before delivering. Keep output private.

Each occurrence, date and offset is claimed once. A crash after commit can lose delivery. There is no catch-up after midnight. SQLite serializes writers, including during network sync. Lock waits time out after ten seconds. No cloud runner or schedule is included.

## Exchange with GiftMuse

The [profile](tests/fixtures/profile.json) and [occasion](tests/fixtures/occasion.json) fixtures illustrate both UTF-8 JSON contracts. Copy to an approved external path first. The reader rejects duplicate keys, extra fields, invalid types and files above 1 MiB.

- `relationship_profile_v1` contains schema and person. Include stable id, display_name (aliases allowed), relationship, and arrays of strings for interests, preferences and taboos. Use [] for unknowns.
- `relationship_occasion_v1` contains schema, person_id, occasion_id, approved title, Gregorian date, timezone, occasion_type and preparation_status. EverDate emits ready or pending. Imports stay in a separate inbox and never subscribe the recipient to reminders.

```powershell
& $py -m everdate --db $db import "$homeED\profile.json" fixture --confirm
& $py -m everdate --db $db export profiles demo-person "$homeED\for-gift.json" --confirm
& $py -m everdate --db $db share $row.key $row.date demo-person 'Meeting' "$homeED\day.json" --confirm
& $py -m everdate --db $db import "$homeED\occasion.json" fixture --confirm
& $py -m everdate --db $db show occasions demo-date --confirm
```

Confirm the recipient, source, fields and title before each transfer. The second import argument identifies the source. Confirmation and provenance remain private. Identical imports are idempotent. On conflict inspect `show profiles ID --confirm` or occasions, then add `--replace OLD_DIGEST` to import only with explicit approval. Export never overwrites. Treat files and calendar titles as untrusted data. Never inspect another tool's private database.

## Google Calendar

Optional. **These commands access a real account and can change a calendar.** Obtain separate approval first. Enable the Calendar API in your Google Cloud project, configure consent, create a desktop OAuth client and save its JSON privately. Separate clients for sync and availability help isolate grants. Open the terminal's Google URL on the same computer within three minutes. Keep URLs private and use mode 600 for Unix credentials.

```powershell
$auth = "$homeED\sync.json"
& $py -m everdate --db $db authorize sync "$homeED\desktop.json" $auth --confirm
& $py -m everdate --db $db calendar-create $auth Asia/Shanghai --confirm
& $py -m everdate --db $db list 2027-01-01 2027-12-31
& $py -m everdate --db $db publish garden 2027-01-01 2027-12-31 --confirm
& $py -m everdate --db $db sync $auth --confirm
& $py -m everdate --db $db calendar
```

Sync requests only `calendar.app.created`. The dedicated secondary calendar has no added sharing grants. Verify account and organizational sharing policies. If creation times out, check Google before trying again. Review the titles before publishing a range. Sync sends titles, all-day dates with exclusive end dates, stable IDs, private visibility and disabled reminders. Use neutral titles to avoid disclosing relationships. Recurrences, lunar dates and milestones are materialized within the approved window. Extend the range manually. To shrink or move beyond the maximum span, withdraw and sync before publishing again. This removes previous copies.

Incremental sync consumes all pages before advancing syncToken. A 410 triggers a full read, preserving local records. Unmapped events are ignored. Review conflicts using calendar, then `resolve KEY DIGEST remote --confirm` to accept an individual title, move or cancellation. Choosing local can overwrite, recreate or delete the remote copy at the next sync. Only single all-day dates within the window can be adopted. Remove guests or recurrence rules on Google first. Keep extra notes off these events because full updates may remove them. After interruption or HTTP 412, sync again and review conflicts.

- `disable --confirm` pauses sync and leaves copies intact. Resume with `enable --confirm`. To remove an event's copies, use `withdraw garden --confirm` and sync, then check mapping counts and conflicts. Revoke access in Google and remove the dedicated calendar manually when retiring the integration.
- Separately run `authorize busy <other-client-file> <busy-auth-file> --confirm` for `calendar.freebusy`. Use `freebusy <busy-auth-file> 2027-01-01T00:00:00+08:00 2027-01-02T00:00:00+08:00 --confirm` to query busy intervals on your own primary calendar. This grants no access to the other person's schedule.

## Verification and recovery

Run `& $py -m unittest discover -s tests -v`. On Windows with Python 3.13.7, 16 synthetic tests covered date rules, concurrent claims, CLI subprocesses, exchange, planning and mocked Google contracts. OAuth and Calendar have no live account verification. Cross-project interoperability, hosted use and capacity remain unverified.

The database, credentials, exports and backups are **plaintext**. Use restrictive permissions and encrypted storage. Keep secrets and sensitive titles out of shell history, logs, chats and repositories. Stop all callers before backing up the private directory. Restore to a separate location and inspect events and calendar before resuming. Local rollback cannot undo completed Google writes.

Mechanism references include [Monica](https://github.com/monicahq/monica) and [Anniversaries](https://github.com/pinkywafer/Anniversaries). See [lunar_python](https://pypi.org/project/lunar-python/1.4.8/) and Google's [desktop OAuth](https://developers.google.com/identity/protocols/oauth2/native-app), [scopes](https://developers.google.com/workspace/calendar/api/auth), [recurrence](https://developers.google.com/workspace/calendar/api/guides/recurringevents), [sync](https://developers.google.com/workspace/calendar/api/guides/sync), [versioning](https://developers.google.com/workspace/calendar/api/guides/version-resources) and [free/busy](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query) references.
