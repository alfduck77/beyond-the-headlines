# Independent watchdog setup

After merging and confirming the workflow appears on main:

- cron-job.org: create a separate job named BTH Independent Watchdog.
- URL: https://api.github.com/repos/alfduck77/beyond-the-headlines/actions/workflows/publication-watchdog.yml/dispatches
- Method POST; body {"ref":"main"}; headers Accept: application/vnd.github+json; Content-Type: application/json; Authorization: Bearer YOUR_TOKEN. Use a GitHub fine-grained token restricted to this repository with Actions read/write (or an existing appropriately scoped token). Never paste the actual token in chat or commit it.
- Schedule: America/Chicago, at 2:30, 3:30, 4:30, 5:30, 6:30 and 7:50 PM daily; adapt UI custom schedule if needed. An hourly check also works because workflow guards prevent out-of-window recovery (but repeated late checks would fail). HTTP 204 means accepted, not published. Verify the watchdog run and the live feed after recovery.
- Test run; check Actions logs. Only main verifies/dispatches; branch push tests never publish.
- Existing production schedule is retained as a backup. Do not authorize a paid fallback.

## Optional failure alerts

Add a repository Actions secret named `BTH_ALERT_WEBHOOK_URL` to receive alerts when the final 7:45 PM Central watchdog check fails or the 3/day recovery cap is reached (no-op if unset):
- **ntfy.sh:** `https://ntfy.sh/your-private-topic` (plain-text POST with `Priority: high`).
- **Discord:** Discord channel webhook URL (JSON `content`).
- **Slack:** Slack incoming webhook URL (JSON `text`).
