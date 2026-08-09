# MailSum

A weekly email digest that connects to your IMAP inbox, filters out noise, and produces a prioritized summary of what actually matters — powered by Claude.

## What it does

Each run fetches the last 14 days of email, sends them to Claude for classification, and writes a Markdown report grouping messages into three tiers:

- **P1 — Critical** (act today): urgent requests, security alerts, escalations
- **P2 — Important** (act within 2–3 days): replies needed, meeting invites, action items
- **P3 — Informational** (no action): FYIs and non-urgent updates

Newsletters, marketing, automated notifications, bots, and spam are filtered out entirely.

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

| Variable | Required | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | Yes | Your Anthropic API key |
| `IMAP_HOST` | Yes | IMAP server hostname (e.g. `imap.gmail.com`) |
| `IMAP_USER` | Yes | Your email address |
| `IMAP_PASS` | Yes | Your email password or app password |
| `IMAP_PORT` | No | IMAP SSL port (default: `993`) |
| `IMAP_MAILBOX` | No | Mailbox to scan (default: `INBOX`) |
| `OUTPUT_DIR` | No | Where to save digest files (default: `./digests`) |
| `SCHEDULE_DAY` | No | Day to run the weekly digest (default: `monday`) |
| `SCHEDULE_TIME` | No | Time to run (24 h, default: `08:00`) |
| `RUN_ON_START` | No | Set to `true` to run immediately on scheduler launch |

**Gmail users:** enable IMAP in Gmail settings and use an [App Password](https://support.google.com/accounts/answer/185833) rather than your main account password.

### 3. Run

**One-shot run:**

```bash
python main.py
```

**Weekly scheduler** (runs every Monday at 08:00 by default):

```bash
python scheduler.py
```

The digest is saved as a Markdown file under `./digests/` (or the directory in `OUTPUT_DIR`) and printed to stdout.

## Project structure

```
.
├── main.py                 # One-shot entry point
├── scheduler.py            # Weekly scheduler
├── src/
│   ├── email_fetcher.py    # IMAP connection and message parsing
│   ├── email_processor.py  # Claude classification and prioritization
│   └── report_generator.py # Markdown report rendering
├── .env.example
└── requirements.txt
```
