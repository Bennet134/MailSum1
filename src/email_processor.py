import json
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import anthropic

from .email_fetcher import EmailMessage


# Cached system prompt — stable across all batches, so the prefix is reused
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
When assessing priority consider: sender relationship (known person vs. unknown), direct personal address vs. automated, presence of explicit deadlines or questions, and potential business or personal impact.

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
    priority: str          # "P1", "P2", or "P3"
    sender: str
    subject: str
    summary: str
    action_required: bool
    action_description: Optional[str]
    date: Optional[datetime] = None   # filled in from the original email after processing


def _format_batch(emails: list[EmailMessage]) -> str:
    parts = []
    for em in emails:
        parts.append(
            f"[ID: {em.id}]\n"
            f"From: {em.sender}\n"
            f"Subject: {em.subject}\n"
            f"Date: {em.date.strftime('%Y-%m-%d %H:%M')}\n"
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

    batches = [emails[i : i + batch_size] for i in range(0, len(emails), batch_size)]

    for batch_num, batch in enumerate(batches, 1):
        print(f"  Processing batch {batch_num}/{len(batches)} ({len(batch)} emails)...")

        user_content = (
            f"Analyze and prioritize these {len(batch)} emails from the past 14 days:\n\n"
            + _format_batch(batch)
        )

        # Stream to handle adaptive thinking overhead without hitting timeouts
        with client.messages.stream(
            model="claude-opus-5",
            max_tokens=8000,
            thinking={"type": "adaptive"},
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},  # reused across all batches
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
                all_relevant.append(ProcessedEmail(
                    id=item["id"],
                    priority=item["priority"],
                    sender=item["sender"],
                    subject=item["subject"],
                    summary=item["summary"],
                    action_required=item.get("action_required", False),
                    action_description=item.get("action_description"),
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

    # Back-fill the original send date from the fetched emails
    date_by_id = {em.id: em.date for em in emails}
    for pe in all_relevant:
        pe.date = date_by_id.get(pe.id)

    return all_relevant, total_filtered
