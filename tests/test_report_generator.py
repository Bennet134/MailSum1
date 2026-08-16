"""Tests for report_generator.py."""

from datetime import datetime

import pytest

from src.email_processor import ProcessedEmail
from src.report_generator import generate_report, _format_entry


def _make_email(
    *,
    id: str = "1",
    priority: str = "P2",
    sender: str = "Alice <alice@example.com>",
    subject: str = "Test subject",
    date: datetime | None = None,
    summary: str = "A test email.",
    action_required: bool = False,
    action_description: str | None = None,
) -> ProcessedEmail:
    return ProcessedEmail(
        id=id,
        priority=priority,
        sender=sender,
        subject=subject,
        date=date or datetime(2026, 8, 10, 9, 0),
        summary=summary,
        action_required=action_required,
        action_description=action_description,
    )


class TestGenerateReport:
    def test_empty_returns_no_emails_message(self):
        report = generate_report([], filtered_count=5, total_emails=5)
        assert "No important emails found" in report
        assert "5" in report  # filtered count in overview table

    def test_overview_counts_are_correct(self):
        emails = [
            _make_email(id="1", priority="P1"),
            _make_email(id="2", priority="P1"),
            _make_email(id="3", priority="P2"),
            _make_email(id="4", priority="P3"),
        ]
        report = generate_report(emails, filtered_count=10, total_emails=14)
        assert "| 🔴 Critical (P1) | 2 |" in report
        assert "| 🟡 Important (P2) | 1 |" in report
        assert "| 🟢 Informational (P3) | 1 |" in report
        assert "| Filtered out (irrelevant) | 10 |" in report

    def test_action_items_section_appears_when_action_required(self):
        emails = [
            _make_email(
                id="1",
                priority="P1",
                action_required=True,
                action_description="Reply by EOD",
            ),
        ]
        report = generate_report(emails, filtered_count=0, total_emails=1)
        assert "⚡ Action Items" in report
        assert "Reply by EOD" in report

    def test_no_action_items_section_when_none_required(self):
        emails = [_make_email(id="1", priority="P2", action_required=False)]
        report = generate_report(emails, filtered_count=0, total_emails=1)
        assert "⚡ Action Items" not in report

    def test_sections_only_include_non_empty_priorities(self):
        emails = [_make_email(id="1", priority="P1")]
        report = generate_report(emails, filtered_count=0, total_emails=1)
        assert "## 🔴 Critical" in report
        # Section headings for empty priorities must be absent (overview table rows are ok)
        assert "## 🟡 Important" not in report
        assert "## 🟢 Informational" not in report

    def test_report_includes_header(self):
        report = generate_report([], filtered_count=0, total_emails=0)
        assert "# Weekly Email Digest" in report
        assert "Generated:" in report
        assert "Period:" in report

    def test_period_days_reflected_in_report(self):
        report = generate_report([], filtered_count=0, total_emails=0, period_days=7)
        # Report is generated; just ensure it runs without error for 7 days
        assert "Weekly Email Digest" in report


class TestFormatEntry:
    def test_includes_subject_sender_summary(self):
        em = _make_email(subject="Meeting request", sender="Bob <bob@co.com>", summary="Bob wants to meet.")
        lines = _format_entry(em)
        joined = "\n".join(lines)
        assert "Meeting request" in joined
        assert "Bob <bob@co.com>" in joined
        assert "Bob wants to meet." in joined

    def test_action_block_shown_when_required(self):
        em = _make_email(action_required=True, action_description="Book the conference room")
        lines = _format_entry(em)
        joined = "\n".join(lines)
        assert "Action needed" in joined
        assert "Book the conference room" in joined

    def test_no_action_block_when_not_required(self):
        em = _make_email(action_required=False)
        lines = _format_entry(em)
        joined = "\n".join(lines)
        assert "Action needed" not in joined

    def test_date_displayed_in_entry(self):
        em = _make_email(date=datetime(2026, 8, 12, 14, 30))
        lines = _format_entry(em)
        joined = "\n".join(lines)
        assert "12 Aug 2026" in joined
