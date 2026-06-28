import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import anthropic

from .email_fetcher import EmailMessage


SYSTEM_PROMPT = """You are a precise email prioritization assistant. Help busy professionals focus on what matters by filtering and prioritizing their inbox.

## Filter OUT (mark as irrelevant) emails that are:
- Newsletters, digests, or bulk mailings (contain unsubscribe links, sent to large lists)
- Marketing, promotional, or sales content
- Automated system/app notifications (CI/CD builds, routine monitoring, status updates)
- Social media alerts (likes, follows, comments, mentions)
- Spam or phishing attempts
- Automated shipping/order confirmations for routine purchases
- GitHub/GitLab bot activity not directly addressed to the user

## Keep as RELEVANT emails that are:
- Direct personal communication from a real person (colleague, friend, family)
- Business emails requiring a response or decision
- Security or account access notifications
- Meeting invitations from humans
- Financial or legal correspondence
- Direct job-related communication

## Priority Levels for KEPT emails:

**P1 — Critical** (act today):
- Urgent requests or questions with near-term deadlines
- Security alerts, account compromises
- Escalations or crises requiring immediate decisions

**P2 — Important** (act within 2–3 days):
- Emails requiring a response
- Meeting invitations / scheduling requests
- Action items and follow-ups
- Important updates from key contacts

**P3 — Informational** (no action needed):
- Useful updates that don't require a reply
- Non-urgent announcements or FYIs

## Evaluation criteria
When assessing relevance and priority, weigh ALL of the following signals:

- **Sender relationship**: Known person vs. unknown; senders flagged as "frequent contact" have an active relationship with the user and deserve extra attention.
- **Personal interaction**: Human-written communication with specific questions, shared context, or direct personal address is more relevant than templated messages.
- **Recipient type**: Directly addressed to the user (To:) signals personal intent; copied (CC:) often means lower urgency unless the content demands action.
- **Thread context**: A reply within an active conversation indicates ongoing personal engagement — weigh this more heavily than an unsolicited new message.
- **Urgency signals**: Explicit deadlines, questions awaiting a reply, escalation language ("urgent", "ASAP", "by EOD"), or time-sensitive decisions.
- **Business/personal impact**: Financial, legal, career, health, or relationship consequences justify higher priority.

## Response format
Respond with ONLY a JSON object — no markdown fences, no explanation — matching this exact schema:
{
  "relevant": [
    {
      "id": "<id from input>",
      "priority": "P1" | "P2" | "P3",
      "sender": "<sender name or email>",
      "subject": "<email subject>",
      "summary": "<2–3 sentences: what the email says and why it matters>",
      "action_required": true | false,
      "action_description": "<specific action needed, or null>"
    }
  ],
  "filtered_out_count": <integer>
}"""

_BATCH_SCHEMA = {
    "type": "object",
    "properties": {
        "relevant": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id":                 {"type": "string"},
                    "priority":          {"type": "string"},
                    "sender":            {"type": "string"},
                    "subject":           {"type": "string"},
                    "summary":           {"type": "string"},
                    "action_required":   {"type": "boolean"},
                    "action_description": {
                        "anyOf": [{"type": "string"}, {"type": "null"}]
                    },
                },
                "required": [
                    "id", "priority", "sender", "subject",
                    "summary", "action_required", "action_description",
                ],
                "additionalProperties": False,
            },
        },
        "filtered_out_count": {"type": "integer"},
    },
    "required": ["relevant", "filtered_out_count"],
    "additionalProperties": False,
}


@dataclass
class ProcessedEmail:
    id: str
    priority: str           # "P1", "P2", or "P3"
    sender: str
    subject: str
    summary: str
    action_required: bool
    action_description: Optional[str]
    date: Optional[datetime] = None


def _format_batch(emails: list[EmailMessage], frequent_senders: Optional[set] = None) -> str:
    parts = []
    for em in emails:
        freq_note = (
            " [frequent contact — multiple emails this period]"
            if frequent_senders and em.sender in frequent_senders
            else ""
        )
        thread_note = "reply in active conversation" if em.is_reply else "new message"
        addr_note = (
            "directly to you (To:)" if em.recipient_type == "to"
            else "copied you (CC:)" if em.recipient_type == "cc"
            else "unknown"
        )
        parts.append(
            f"[ID: {em.id}]\n"
            f"From: {em.sender}{freq_note}\n"
            f"Subject: {em.subject}\n"
            f"Date: {em.date.strftime('%Y-%m-%d %H:%M')}\n"
            f"Thread: {thread_note}\n"
            f"Addressed: {addr_note}\n"
            f"Preview: {em.body_preview or '(empty body)'}"
        )
    return "\n\n---\n\n".join(parts)


def process_emails(
    client: anthropic.Anthropic,
    emails: list[EmailMessage],
    batch_size: int = 25,
) -> tuple[list[ProcessedEmail], int]:
    """Classify and prioritize emails using Claude.

    Returns a tuple of (relevant_emails, total_filtered_count).
    """
    all_relevant: list[ProcessedEmail] = []
    total_filtered = 0

    # Senders with 2+ emails signal an active relationship — passed as context to Claude
    sender_counts = Counter(em.sender for em in emails)
    frequent_senders = {s for s, c in sender_counts.items() if c >= 2}

    # Index for date lookup when building ProcessedEmail objects
    email_by_id = {em.id: em for em in emails}

    batches = [emails[i : i + batch_size] for i in range(0, len(emails), batch_size)]

    for batch_num, batch in enumerate(batches, 1):
        print(f"  Processing batch {batch_num}/{len(batches)} ({len(batch)} emails)...")

        user_content = (
            f"Analyze and prioritize these {len(batch)} emails from the past 14 days:\n\n"
            + _format_batch(batch, frequent_senders)
        )

        with client.messages.stream(
            model="claude-opus-4-8",
            max_tokens=8000,
            thinking={"type": "adaptive"},
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": user_content}],
            output_config={
                "format": {
                    "type": "json_schema",
                    "schema": _BATCH_SCHEMA,
                }
            },
        ) as stream:
            final = stream.get_final_message()

        text = next((b.text for b in final.content if b.type == "text"), "")

        try:
            result = json.loads(text)
            for item in result.get("relevant", []):
                original = email_by_id.get(item["id"])
                all_relevant.append(ProcessedEmail(
                    id=item["id"],
                    priority=item["priority"],
                    sender=item["sender"],
                    subject=item["subject"],
                    summary=item["summary"],
                    action_required=item.get("action_required", False),
                    action_description=item.get("action_description"),
                    date=original.date if original else None,
                ))
            total_filtered += result.get("filtered_out_count", 0)

            cache_read = final.usage.cache_read_input_tokens or 0
            print(
                f"    → {len(result.get('relevant', []))} relevant, "
                f"{result.get('filtered_out_count', 0)} filtered "
                f"(cache_read={cache_read} tokens)"
            )
        except (json.JSONDecodeError, KeyError) as exc:
            print(f"  Warning: failed to parse response for batch {batch_num}: {exc}")

    return all_relevant, total_filtered
