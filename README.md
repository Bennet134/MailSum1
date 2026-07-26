# MailSum — Weekly Email Digest

Fetches your inbox once a week, filters out noise, and produces a prioritized Markdown digest using Claude AI.

## What it does

- Connects to your email via IMAP and retrieves all messages from the last 14 days
- Uses Claude Opus 5 to filter out newsletters, ads, and automated notifications
- Prioritizes relevant emails into three tiers:
  - **P1 Critical** — act today (urgent requests, security alerts)
  - **P2 Important** — act within 2–3 days (responses needed, meetings)
  - **P3 Informational** — good to know, no reply needed
- Saves a Markdown report to `./digests/digest_YYYYMMDD_HHMMSS.md`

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

Required variables:

| Variable | Description |
|---|---|
| `ANTHROPIC_API_KEY` | Your Anthropic API key |
| `IMAP_HOST` | IMAP server hostname (e.g. `imap.gmail.com`) |
| `IMAP_USER` | Email address / IMAP username |
| `IMAP_PASS` | IMAP password or app password |

Optional variables:

| Variable | Default | Description |
|---|---|---|
| `IMAP_PORT` | `993` | IMAP SSL port |
| `IMAP_MAILBOX` | `INBOX` | Mailbox to scan |
| `OUTPUT_DIR` | `./digests` | Where to save reports |
| `SCHEDULE_DAY` | `monday` | Day of week to run |
| `SCHEDULE_TIME` | `08:00` | Time to run (24h format) |
| `RUN_ON_START` | `false` | Run immediately on scheduler start |

### Gmail setup

Enable IMAP in Gmail settings, then generate an [App Password](https://support.google.com/accounts/answer/185833) and use it as `IMAP_PASS`.

## Usage

### Run once

```bash
python main.py
```

### Run on a schedule (weekly)

```bash
python scheduler.py
```

The scheduler runs indefinitely and fires the digest on the configured day and time. Set `RUN_ON_START=true` in `.env` to also run immediately on launch.

## Output

Reports are saved as Markdown files in `./digests/` and also printed to stdout:

```
# Weekly Email Digest
> Generated: Monday, 21 July 2026 at 08:00
> Period: 07 Jul – 21 Jul 2026

## Overview
| | Count |
|---|---:|
| Total emails analyzed | 142 |
| Filtered out (irrelevant) | 118 |
| Relevant emails | 24 |
| 🔴 Critical (P1) | 2 |
| 🟡 Important (P2) | 14 |
| 🟢 Informational (P3) | 8 |

---

## 🔴 Critical — Act Today

### Contract renewal deadline — respond by Friday
**From:** legal@acme.com
...
```
