# MailSum1 — Weekly Email Digest

A Python tool that runs once a week, fetches the last 14 days of email via IMAP, filters out noise (newsletters, automated notifications, marketing), and produces a compact prioritized Markdown digest using Claude.

## How it works

1. **Fetch** — connects to any IMAP mailbox (read-only) and retrieves all messages from the past 14 days.
2. **Filter & prioritize** — sends emails in batches of 25 to Claude, which classifies each message as:
   - **Filtered out** — newsletters, promotional mail, bot activity, automated notifications
   - **P1 Critical** — act today (security alerts, urgent requests, escalations)
   - **P2 Important** — act within 2–3 days (meetings, required responses, key updates)
   - **P3 Informational** — no action needed (FYIs, non-urgent announcements)
3. **Report** — writes a Markdown file to `./digests/` with an overview table and per-priority sections.

## Setup

### 1. Clone and install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp .env.example .env
# Edit .env with your credentials
```

| Variable | Description | Default |
|---|---|---|
| `ANTHROPIC_API_KEY` | Anthropic API key | required |
| `IMAP_HOST` | IMAP server hostname | required |
| `IMAP_PORT` | IMAP port | `993` |
| `IMAP_USER` | Email address | required |
| `IMAP_PASS` | IMAP password or app password | required |
| `IMAP_MAILBOX` | Mailbox to read | `INBOX` |
| `OUTPUT_DIR` | Directory for digest files | `./digests` |
| `SCHEDULE_DAY` | Day to run the digest | `monday` |
| `SCHEDULE_TIME` | Time to run (HH:MM) | `08:00` |
| `RUN_ON_START` | Run immediately on scheduler start | `false` |

**Gmail users:** generate an App Password at <https://myaccount.google.com/apppasswords> and use it as `IMAP_PASS`.

### 3. Run once

```bash
python main.py
```

### 4. Run on a weekly schedule

```bash
python scheduler.py
```

The scheduler polls every 30 seconds and fires the digest at the configured day and time. Set `RUN_ON_START=true` to also run immediately on startup.

## Output

Digests are saved as `digests/digest_YYYYMMDD_HHMMSS.md`. Each digest contains:

- **Overview table** — total emails scanned, filtered count, and breakdown by priority
- **Critical section (🔴 P1)** — emails needing same-day action
- **Important section (🟡 P2)** — emails needing action within the week
- **Informational section (🟢 P3)** — useful but non-urgent updates

## Architecture

```
main.py                  # one-shot entry point
scheduler.py             # weekly cron wrapper
src/
  email_fetcher.py       # IMAP connection, header decoding, body extraction
  email_processor.py     # Claude classification with adaptive thinking + prompt caching
  report_generator.py    # Markdown digest generation
```

Prompt caching is enabled on the system prompt so the classification context is reused across all batches in a single run, keeping token costs low.
