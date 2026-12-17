# Offline calendar export

[calendar_export.py](../calendar_export.py) creates a local `.ics` snapshot of dated commitments or proposed work blocks. It does not connect to a calendar account, inspect availability, schedule reminders, send invitations or update memory. Any import into a calendar is a separate user action.

Use a trusted source checkout. Set `VAULT` to a disposable folder such as the one in the [work session walkthrough](workflows.md). Choose an existing private output directory outside any Git working tree.

## Preview upcoming commitments

```sh
python3 calendar_export.py --root "$VAULT" --project atlas --context work deadlines --days 14
```

This returns JSON with the date, revision, projects, events, excluded review count and a digest. The window starts today on the host and covers 1 to 366 days. The default is seven days. Use `--include-project boreal` before `deadlines` to include another project.

- Deadlines and follow-ups appear as all-day entries. A deadline and follow-up for the same task on the same day share one entry. They leave time available on the calendar.
- Tasks awaiting verification are excluded. Blocked work can still have a real deadline. The description identifies its saved status.
- Completed tasks, overdue dates, personal goals and undated tasks stay out. Use `/attention` to review overdue items.
- A repeating task exports only the saved occurrence. Complete it in memory before exporting the next one.

## Preview a timed work plan

```sh
python3 calendar_export.py --root "$VAULT" --project atlas --context work blocks --start 14:30 --minutes 60
```

The planner uses the same estimates and dependencies as `/schedule 60`. The proposed sequence starts today at the specified clock time, even if that time has already passed. Entries are tentative, in floating local time, with no timezone conversion. Check the date and local timezone before importing, especially across a midnight or daylight saving change. Conditional blocks list required task IDs. An imported calendar cannot check that the prerequisites actually succeeded.

## Write the reviewed file

Inspect the event titles, dates, descriptions and IDs. They are private data. Set `DIGEST` to the digest for the specific preview you accepted and repeat that command with a fresh output path and the approval option. For the timed example, use the following.

```sh
EXPORT_DIR=$(mktemp -d)
python3 calendar_export.py --root "$VAULT" --project atlas --context work \
  --output "$EXPORT_DIR/atlas.ics" --approval "$DIGEST" \
  blocks --start 14:30 --minutes 60
```

The digest identifies the regenerated proposal. It does not authenticate a user. Keep approval and file access in a trusted host. The tool checks for revision or date changes, refuses empty exports, and creates a new private file with mode 0600. It needs a POSIX destination with hard link support. An existing file or symlink stops the export. The file is unencrypted.

The writer follows [RFC 5545](https://www.rfc-editor.org/rfc/rfc5545.html) for iCalendar text escaping, UTF-8 line folding and exclusive end times. Event identifiers are stable for the same project, task lineage, event label and start. Calendar applications differ in how they handle reimported events. Review old entries manually when a date changes or a task is retired.
