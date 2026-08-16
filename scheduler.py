"""Weekly scheduler — runs the email digest on a configurable day and time."""

import os
import time
from datetime import datetime

import schedule
from dotenv import load_dotenv

from main import run_digest


def _job() -> None:
    print(f"\n{'='*60}")
    print(f"Digest started at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)
    days = int(os.environ.get("LOOKBACK_DAYS", "14"))
    try:
        run_digest(output_dir=os.environ.get("OUTPUT_DIR", "./digests"), days=days)
    except Exception as exc:
        print(f"Error: {exc}")


if __name__ == "__main__":
    load_dotenv()

    run_day = os.environ.get("SCHEDULE_DAY", "monday")
    run_time = os.environ.get("SCHEDULE_TIME", "08:00")

    # schedule.every().monday.at("08:00").do(job) — built dynamically
    getattr(schedule.every(), run_day).at(run_time).do(_job)

    print(f"Scheduler active. Digest runs every {run_day.capitalize()} at {run_time}.")
    print("Press Ctrl+C to stop.")

    if os.environ.get("RUN_ON_START", "").lower() == "true":
        print("RUN_ON_START=true — running digest now…\n")
        _job()

    while True:
        schedule.run_pending()
        time.sleep(30)
