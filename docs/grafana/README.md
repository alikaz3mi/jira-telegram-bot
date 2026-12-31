# Grafana dashboards of the support tickets

| File | Shows |
|---|---|
| `support-okrs.json` | The key results of `config/support_okrs.yaml`, their weekly trend, and every ticket that missed one |
| `support-tickets.json` | Open tickets, owners, root causes, channels, and the lists behind them |

## Import

1. In Grafana: **Dashboards → New → Import**, upload the file.
2. Grafana asks for **PostgreSQL**. Choose the data source of the `jira_telegram_bot` database. Its name does not matter.
3. Import the second file the same way. The two link to each other.

## What the numbers need

- The sync reads what changed, waits `SYNC_INTERVAL_MINUTES` (10) and starts again. Once a night, after 02:00 Tehran, it
  reads everything; that round takes about 20 minutes.
- The data comes from `jira_sync_service`. The tile «تازگی داده» shows how old it is; red means more than a day,
  and then nothing else on the board is current.
- `support-okrs.json` opens with Telegram tickets only. Those exist since 2026-12-29, so the board is empty until
  a sync has run after that day. «همه باگ‌ها و تیکت‌های پارسچت» in the list «محدوده» also shows older bugs.
- The sync never deletes a row, so issues that were moved or deleted in Jira stay in the database. The boards leave out
  every row the last full sync of PARSCHAT did not refresh.
- A ticket counts for a key result once its outcome is known. An open ticket whose time is over counts as missed.
- The first response is the moment the assignee says by when it will be fixed. The ticket bot writes that into the due
  date, and the sync stores the moment in `fix_time_given_at` (migration 013). Other messages do not count, nor does a
  due date set by somebody else. A manager's `/eta` counts, because the bot writes it. A ticket fixed within the limit
  counts as met. When Jira is down, the due date and so the moment come later.
- The table under the tiles shows how many tickets each percentage comes from. The poster answer counts any move to
  Done, whoever made it.

## Changing a target

Change `config/support_okrs.yaml` and the dashboard: the hidden constants (`fix_hours`, `fix_target`, `holidays`, …), the
thresholds of the four tiles and their titles. `test_dashboard_has_the_same_targets` compares constants and thresholds.
The working day, 09:00 to 18:00, is written in the queries.
