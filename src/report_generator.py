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

    # Quick-action checklist: P1 items + action-required P2 items in a scannable list
    action_items = by_priority["P1"] + [e for e in by_priority["P2"] if e.action_required]
    if action_items:
        lines += ["---", "", "## ⚡ Actions Required", ""]
        for em in action_items:
            badge = "🔴" if em.priority == "P1" else "🟡"
            action = em.action_description or "Follow up"
            lines.append(f"- {badge} **{em.subject}** _(from {em.sender})_ — {action}")
        lines += ["", ""]

    for priority, heading in _PRIORITY_SECTIONS:
        emails = by_priority[priority]
        if not emails:
            continue
        lines += ["---", "", f"## {heading}", ""]
        for em in emails:
            lines += _format_entry(em)

    return "\n".join(lines)


def _format_entry(em: ProcessedEmail) -> list[str]:
    date_str = f" · {em.date.strftime('%d %b, %H:%M')}" if em.date else ""
    lines = [
        f"### {em.subject}",
        f"**From:** {em.sender}{date_str}",
        "",
        em.summary,
    ]
    if em.action_required and em.action_description:
        lines += ["", f"> **Action needed:** {em.action_description}"]
    lines += ["", ""]
    return lines
