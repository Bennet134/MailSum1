"""Run the weekly email digest once and exit."""

import os
import sys
from datetime import datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from src.email_fetcher import fetch_emails
from src.email_processor import process_emails
from src.report_generator import generate_report


def run_digest(output_dir: str = "./digests") -> str:
    load_dotenv()

    _require_env("ANTHROPIC_API_KEY", "IMAP_HOST", "IMAP_USER", "IMAP_PASS")

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    period_days = int(os.environ.get("DAYS_TO_FETCH", "14"))

    print(f"[{_ts()}] Fetching emails (last {period_days} days)…")
    emails = fetch_emails(
        host=os.environ["IMAP_HOST"],
        username=os.environ["IMAP_USER"],
        password=os.environ["IMAP_PASS"],
        port=int(os.environ.get("IMAP_PORT", "993")),
        mailbox=os.environ.get("IMAP_MAILBOX", "INBOX"),
        days=period_days,
    )
    print(f"[{_ts()}] Found {len(emails)} emails")

    if not emails:
        print("Nothing to process.")
        return ""

    print(f"[{_ts()}] Processing with Claude…")
    processed, filtered_count = process_emails(client, emails, period_days=period_days)
    print(
        f"[{_ts()}] Done — {len(processed)} relevant, "
        f"{filtered_count} filtered, "
        f"{len(emails) - len(processed) - filtered_count} unaccounted"
    )

    report = generate_report(
        processed,
        filtered_count,
        total_emails=len(emails),
        period_days=period_days,
    )

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    out_path = Path(output_dir) / f"digest_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    out_path.write_text(report, encoding="utf-8")

    print(f"[{_ts()}] Saved → {out_path}\n")
    print(report)
    return str(out_path)


def _require_env(*keys: str) -> None:
    missing = [k for k in keys if not os.getenv(k)]
    if missing:
        print(f"Error: missing required env vars: {', '.join(missing)}")
        sys.exit(1)


def _ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


if __name__ == "__main__":
    run_digest(output_dir=os.environ.get("OUTPUT_DIR", "./digests"))
