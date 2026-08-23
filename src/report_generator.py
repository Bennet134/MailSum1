from datetime import datetime, timedelta

from .email_processor import ProcessedEmail

_PRIORITY_SECTIONS = [
    ("P1", "🔴 Critical — Act Today"),
    ("P2", "🟡 Important — Act This Week"),
    ("P3", "🟢 Informational — Good to Know"),
]


def generate_report(
    processed: list[ProcessedEmail],
    filtered_count: int,
    total_emails: int,
    period_days: int = 14,
) -> str:
    now = datetime.now()
    period_start = now - timedelta(days=period_days)

    by_priority = {p: [e for e in processed if e.priority == p] for p, _ in _PRIORITY_SECTIONS}
    p1_count = len(by_priority["P1"])
    p2_count = len(by_priority["P2"])
    p3_count = len(by_priority["P3"])

    lines = [
        "# Weekly Email Digest",
        f"> **Generated:** {now.strftime('%A, %d %B %Y at %H:%M')}  ",
        f"> **Period:** {period_start.strftime('%d %b')} – {now.strftime('%d %b %Y')}",
        "",
        "## Overview",
        "",
        "| | Count |",
        "|---|---:|",
        f"| Total emails analyzed | {total_emails} |",
        f"| Filtered out (irrelevant) | {filtered_count} |",
        f"| Relevant emails | {len(processed)} |",
        f"| 🔴 Critical (P1) | {p1_count} |",
        f"| 🟡 Important (P2) | {p2_count} |",
        f"| 🟢 Informational (P3) | {p3_count} |",
        "",
    ]

    if not processed:
        lines += [
            "---",
            "",
            "_No important emails found. All messages in the past 14 days were filtered as irrelevant._",
        ]
        return "\n".join(lines)

    # Quick-scan action items table (all priorities combined)
    actionable = sorted(
        [e for e in processed if e.action_required and e.action_description],
        key=lambda e: {"P1": 0, "P2": 1, "P3": 2}.get(e.priority, 9),
    )
    if actionable:
        lines += [
            "---",
            "",
            "## ⚡ Action Items",
            "",
            "| Priority | From | Subject | Action needed |",
            "|---|---|---|---|",
        ]
        _BADGE = {"P1": "🔴 P1", "P2": "🟡 P2", "P3": "🟢 P3"}
        for em in actionable:
            subj = em.subject[:45] + "…" if len(em.subject) > 45 else em.subject
            act = (em.action_description or "")[:70]
            if em.action_description and len(em.action_description) > 70:
                act += "…"
            lines.append(f"| {_BADGE.get(em.priority, em.priority)} | {em.sender} | {subj} | {act} |")
        lines += [""]

    for priority, heading in _PRIORITY_SECTIONS:
        emails = by_priority[priority]
        if not emails:
            continue
        lines += ["---", "", f"## {heading}", ""]
        for em in emails:
            lines += _format_entry(em)

    return "\n".join(lines)


def _format_entry(em: ProcessedEmail) -> list[str]:
    date_str = em.date.strftime("%d %b %Y") if em.date else "—"
    lines = [
        f"### {em.subject}",
        f"**From:** {em.sender}  ",
        f"**Date:** {date_str}",
        "",
        em.summary,
    ]
    if em.action_required and em.action_description:
        lines += ["", f"> **Action needed:** {em.action_description}"]
    lines += ["", ""]
    return lines
