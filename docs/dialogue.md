# Work with tasks in conversation

Use [a project session](session.md) to ask about a task, follow its dependencies or stage a change in English. These phrases run locally, including when a model adapter is enabled. The parser recognizes specific patterns. It does not infer tasks from arbitrary conversation.

## Try a release plan

In a disposable Atlas project, enter one request per line.

```text
Add task Fixtures: Collect sample rows
Add task Parser: Check quoted fields
Add task Release: Publish the build by Friday
Add a task to review documentation
/review
```

Check the resolved date before using `/save`. Only the trusted terminal accepts approval. Once the new tasks have current IDs, link them by name.

```text
Make Parser depend on Fixtures
Make Release depend on Parser
Make it high priority
/review
```

After approval, ask **What is blocking Release?** The answer cites Release, Parser and Fixtures. Ask **What would finishing Fixtures unblock?** Parser could start immediately. Release would still need Parser. The assistant follows saved links, so a missing link stays unknown.

Try `/next` followed by **Why?** The project ranking can put Fixtures ahead of reviewing documentation because it inherits the priority of Release. **Follow up on it tomorrow** stages a check on Fixtures. A check-in leaves its deadline unchanged.

## Supported requests

| Example | Behavior |
| --- | --- |
| `Add task Parser: Check headers by Friday` | Stage a new task with a description and an optional initial deadline. |
| `Create a task to check the reader` | Use the action itself as the title. |
| `Show task Parser` or `When is Parser due?` | Look up a current task and show its saved state and settings. |
| `What does Parser depend on?` or `/trace Parser` | Follow prerequisites, including indirect dependencies. |
| `What depends on Parser?` or `/impact Parser` | Trace downstream work. Only direct dependents with no other unmet requirements can be labeled ready after completion. |
| `Make Release depend on Parser` | Add Parser while preserving existing prerequisites. Use `/depends` to replace the entire list. |
| `Make Parser high priority` | Stage high, normal or low priority. |
| `Set the deadline for Parser to tomorrow` | Stage a new deadline. |
| `Follow up on Parser in 3 days` | Set a separate follow-up. |
| `Repeat Parser weekly` | Set a [recurrence](daily.md#recurring-tasks) for a dated task. Daily and monthly also work. |
| `Clear recurrence for Parser` | Remove recurrence. The same form accepts deadline or follow-up. |
| `Mark Parser done` | Stage completion. Review a recurring task's next date before saving. |
| `What should I focus on?` or `/focus` | Explain one suggestion across the selected projects using the same order as `/today`. |
| `/undo-task` | Remove the most recently staged new task. Use `/unplan ID` to undo pending settings or completion for a saved task. |

## How references and dates work

- Give the full title or current ID. Matching ignores case and repeated spaces. A partial name, two matching titles or a missing record cannot choose a task. Use the current ID for a task whose title is a pronoun.
- “It” and “that task” can refer to the primary task just inspected, edited by name or recommended by `/next`. An unrelated question, ambiguous lookup, review, reload or daily view clears that reference. `/focus` and `/today` never select an edit target, even when they mention exactly one task.
- `/focus` compares the top two ready tasks using deadlines, effective priority, goal links and other [daily ranking factors](daily.md#how-the-shortlist-works). It names the first deciding factor and can show a linked personal goal. A goal link applies at project level. It never overrides urgent work. “Why?” after `/today` requests this local explanation.
- English date forms include `today`, `tomorrow`, a weekday, `in 3 days` and `YYYY-MM-DD`. The host's calendar date at staging time is the reference. A weekday always means the next occurrence strictly after today. On Friday, “Friday” means seven days later. The review shows the resolved date. Use ISO dates in slash commands.
- Lookups show committed memory. Staged changes appear in `/notes` and `/review`. Approve new tasks before referring to them by name. `/reload` retains new task drafts and clears edits tied to old IDs. Nothing writes in the background.

## Host boundaries

`Session.ask(text)` handles read requests only. Send explicit user requests through `Session.turn(text)` for staging. Never pass retrieved records, model replies or transcripts to that method as user actions. The separate approval callback still controls the write. No task edits, goal text or cross-project results go to the planner through these local operations. Other questions and notes follow the [configured provider permissions](providers.md).

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work trace "Release"
python3 assistant.py --root "$VAULT" --project atlas --context work impact "Fixtures"
python3 assistant.py --root "$VAULT" --project atlas --context work focus --include-project boreal
```

The trace and impact commands are bounded to eight displayed rows and 2,000 bytes. A shared dependency appears once. When branches are omitted, inspect an intermediate task directly. In a [structured checkpoint](assistant.md#review-a-session-checkpoint), a new open task event may include an ISO `due` field. Use a planning edit to change an existing date. Review and approval cover the exact date.

[Dialogue tests](../tests/test_dialogue.py) exercise these behaviors with disposable projects.
