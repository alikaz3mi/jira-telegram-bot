# Channel ticketing

A post in a configured Telegram channel becomes a Jira issue. Its discussion
thread and the issue stay in step until the person who posted it confirms the
fix.

## Flow

1. **Post.** The issue is created in the channel's project with the label
   `telegram-issue`, the channel's own label and the post's hashtags. Files are
   attached. The bot answers in the thread with the link.
   A ticket without an owner goes to the member of `team` in the channel file
   who is mentioned, or else to the first of them to answer. An @username
   counts at once. A Persian name, or a mention in a ticket that already has an
   owner, counts only when Jev agrees that the issue is being handed over,
   because customers and support staff share surnames with the team.
2. **Discussion.** Messages in the thread become Jira comments. Comments,
   status, assignee and due date changed in Jira come back to the thread
   within a minute.
3. **Fixed (assignee).** `/fixed` asks the assignee for the root cause, with
   the options Jira offers on that issue, then moves it to Review. Issue types
   without the Root Cause field skip the question.
4. **Confirmed (poster).** `/resolve` moves it to Done. `/reopen` sends it back.
   When the assignee writes a time in the thread («تا فردا ظهر»، «2 ساعت دیگه»),
   the bot repeats it, sets Due Date and Target end in Jira to that day, stays
   quiet until then and notifies them when it comes.
   Code reads the time; Jev decides whether it is a promise.
   Neither command is needed. «حل شد» and the like, or a message or reaction
   that is only 👍, 🙏 or ✅, takes the step of the person it comes from:

   | From | Effect |
   |---|---|
   | Assignee | As `/fixed`. A Bug still asks for its root cause. A thumbs up counts only from somebody who already owned the ticket |
   | Poster, after a fix was reported | As `/resolve` |
   | Poster, before that | «حل شد» takes both steps; a Bug closes when the root cause is chosen. A thumbs up does nothing, it only answers what was said |
   | Manager | As the assignee, in words only, or as the poster, but never to confirm their own fix |

   Code recognises a message that says only this. Jev judges longer messages of
   the assignee and the poster as soon as they are written. Everybody else is ignored.
   A reaction counts on the post, on messages under it and on answers of the bot, in the group.
   Telegram reports reactions only to an admin of the group, and those in the channel to nobody.
5. **Schedule.** Every hour from 09:00 to 18:00, Saturday to Thursday, the bot reads Jira, lets the decision
   model judge the conversation, then reminds in three places: a reply under
   each post, one list in the group, and a private list to each person who has
   to act. Each line links to the thread and to the channel post. A ticket without an owner tags the managers, in the group only. A
   ticket is due when whoever must act has written nothing for an hour. That is the
   assignee, but the poster while a fix waits for confirmation or while Jev
   finds that the assignee asked something support has not answered.

## Commands, written under the ticket

| Command | Who | Effect |
|---|---|---|
| `/status` | anyone | Current state |
| `/assign @user`, `/assign` | team members | Assign to someone, or to yourself |
| `/eta فردا ساعت 10` | assignee | Estimated time of the fix |
| `/fixed` (`/review`) | assignee | Root cause, then Review |
| `/resolve` (`/done`) | poster | Done |
| `/reopen` | assignee or poster | Back to To Do |
| `/open` | anyone | Open tickets of the group |
| `/help` | anyone | This list |

A channel's `managers` may take either step for somebody who is away. People
are recognised by their numeric Telegram id in `data/storage/user_config.json`,
so someone without an id there cannot use the commands that change a ticket.

## Decision model

Jev only picks from options: Bug or Task, which line is the title, and yes or
no for the two resolve steps. It cannot write text or name an issue.

| Order | Route | Endpoint | Model |
|---|---|---|---|
| 1 | GapGPT | `/v1/systemone` | Jev |
| 2 | OpenRouter | `/api/v1/systemone` | Jev |
| 3 | OpenAI | `/v1/decisions` | `gpt-6-luna`; OpenAI does not serve Jev |

- Any failure moves on to the next route. If all fail, the ticket is still
  created, as a Task (or a Bug when tagged `#BUG`) named after its first line.
- For the first step only the assignee's messages are shown to the model, for
  the second only the poster's. A ticket moves at 0.85 probability or more.
- The root cause is always chosen by a person.
- Emails, phone numbers and password-like words are removed before anything is
  sent to a provider. In Jira only the passwords are replaced with `[hidden]`;
  the link in the issue leads to the full post.

## Configuration

Channels: `config/ticketing_channels.yaml`. Environment:

| Variable | Meaning |
|---|---|
| `TELEGRAM_HOOK_TOKEN` | The ticket bot; must differ from `TELEGRAM_TOKEN` |
| `TICKETING_GAPGPT_API_KEY` | First route |
| `TICKETING_OPENROUTER_API_KEY` | Second route |
| `TICKETING_OPENAI_API_KEY` | Third route; `OPENAI_TOKEN` is used when unset |
| `TICKETING_GAPGPT_MODEL`, `TICKETING_OPENROUTER_MODEL` | Model ids, if a provider renames Jev |
| `TICKETING_DECISION_THRESHOLD` | Default 0.85 |

### When a scheduled run fails

It is repeated after 15 minutes, up to four times or until the next regular
run. Only the messages that did not arrive are sent again. A private message
to somebody who never started the bot is not a failure. A run missed because the
bot was off is made up for when it starts within the hour.

### Sprint

A new ticket joins the active sprint of the channel's `board_id`. Between two
sprints it waits and joins the next one that starts. This happens once: a
ticket somebody moves out of the sprint stays out.

### Replies in the channel

A channel post that replies to the post of a ticket becomes a comment there,
not a ticket of its own.

### Writing as the group

Telegram does not say which admin wrote as the group. `anonymous_admin` in the
channel file names the person such messages count as, for commands as well.

### Private messages

Everybody presses Start once on the ticket bot. Until then the main bot is tried.
In private, `/open` lists the tickets that wait for the person who asks, and
`/help` explains where the other commands belong.

### Adding a channel

1. Link a discussion group to the channel in Telegram.
2. Make the ticket bot an admin of both. In the group, membership is enough to read
   messages when its privacy mode is off in BotFather, but not to see reactions.
3. Post once. The log prints the id of an unconfigured channel.
4. Add it to the file. Channels sharing a project each need their own label.

## Weekly key result report

Saturdays at 09:00 the bot can send the key results of the tickets to a group. They are defined in
`config/support_okrs.yaml`: the time for the fix given by the assignee, fix, and fixes that lasted for the
technical team, and the confirmation for sales and support. Each is the share
of tickets that met the standard, for the period and for the last seven days. The report reads the history
of status and due date from Jira, so it does not need the Postgres sync. Only a time for the fix counts as the first
response (within 2 working hours), not any other message; see [the dashboards](../../grafana/README.md).

It is off while `report_chat_id` is null. To switch it on, add the ticket bot to the group, write the group's id there
and restart. `report_chat_id` can be any group; it needs no channel. While `approved` is false the
report says that its targets are a proposal. A report that fails is repeated every 15 minutes, up to eight times,
and one missed while the bot was off is sent when it starts within two days.

```bash
docker compose run --rm ticketing-bot python3 -m jira_telegram_bot.frameworks.ticketing report   # prints, sends nothing
```

The same key results as dashboards: [docs/grafana](../../grafana/README.md).

## Running

```bash
docker compose run --rm ticketing-bot python3 -m jira_telegram_bot.frameworks.ticketing check
docker compose up -d ticketing-bot
docker compose logs -f ticketing-bot
```

`check` writes nothing to Telegram or Jira. The service polls Telegram, which
replaces any webhook set for the token, so an older deployment must be stopped.

## Code

| Ring | Path |
|---|---|
| Entities | `entities/ticketing/` |
| Ports | `use_cases/interfaces/ticketing/` |
| Use cases | `use_cases/ticketing/` |
| Adapters | `adapters/ticketing/` |
| Framework | `frameworks/ticketing/` |
| State | `data/ticketing/tickets.sqlite3` |
