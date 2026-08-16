import json
import time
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
- Any email marked [BULK/LIST] in the input (pre-detected as a list email)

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
    priority: str            # "P1", "P2", or "P3"
    sender: str
    subject: str
    date: datetime
    summary: str
    action_required: bool
    action_description: Optional[str]


def _format_batch(emails: list[EmailMessage]) -> str:
    parts = []
    for em in emails:
        bulk_tag = " [BULK/LIST]" if em.is_bulk else ""
        parts.append(
            f"[ID: {em.id}]{bulk_tag}\n"
            f"From: {em.sender}\n"
            f"Subject: {em.subject}\n"
            f"Date: {em.date.strftime('%Y-%m-%d %H:%M')}\n"
            f"Preview: {em.body_preview or '(empty body)'}"
        )
    return "\n\n---\n\n".join(parts)


def _call_claude_with_retry(
    client: anthropic.Anthropic,
    *,
    model: str,
    max_tokens: int,
    system: list,
    messages: list,
    output_config: dict,
    max_retries: int = 3,
) -> anthropic.types.Message:
    """Stream a Claude message with exponential-backoff retry on transient errors."""
    delay = 2.0
    last_exc: Exception = RuntimeError("No attempts made")

    for attempt in range(1, max_retries + 1):
        try:
            with client.messages.stream(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
                output_config=output_config,
            ) as stream:
                return stream.get_final_message()
        except (anthropic.APIStatusError, anthropic.APITimeoutError, anthropic.APIConnectionError) as exc:
            last_exc = exc
            if attempt < max_retries:
                print(f"    API error (attempt {attempt}/{max_retries}): {exc}. Retrying in {delay:.0f}s…")
                time.sleep(delay)
                delay *= 2
            else:
                print(f"    API error (attempt {attempt}/{max_retries}): {exc}. Giving up.")

    raise last_exc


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

    # Index original dates for re-attachment to results
    date_by_id = {em.id: em.date for em in emails}

    batches = [emails[i : i + batch_size] for i in range(0, len(emails), batch_size)]

    for batch_num, batch in enumerate(batches, 1):
        print(f"  Processing batch {batch_num}/{len(batches)} ({len(batch)} emails)…")

        user_content = (
            f"Analyze and prioritize these {len(batch)} emails from the past 14 days:\n\n"
            + _format_batch(batch)
        )

        try:
            final = _call_claude_with_retry(
                client,
                model="claude-sonnet-5",
                max_tokens=8000,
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
            )
        except Exception as exc:
            print(f"  Skipping batch {batch_num} after repeated failures: {exc}")
            continue

        text = next((b.text for b in final.content if b.type == "text"), "")

        try:
            result = json.loads(text)
            for item in result.get("relevant", []):
                all_relevant.append(ProcessedEmail(
                    id=item["id"],
                    priority=item["priority"],
                    sender=item["sender"],
                    subject=item["subject"],
                    date=date_by_id.get(item["id"], datetime.now()),
                    summary=item["summary"],
                    action_required=item.get("action_required", False),
                    action_description=item.get("action_description"),
                ))
            total_filtered += result.get("filtered_out_count", 0)

            cache_read = getattr(final.usage, "cache_read_input_tokens", 0) or 0
            print(
                f"    → {len(result.get('relevant', []))} relevant, "
                f"{result.get('filtered_out_count', 0)} filtered "
                f"(cache_read={cache_read} tokens)"
            )
        except (json.JSONDecodeError, KeyError) as exc:
            print(f"  Warning: failed to parse response for batch {batch_num}: {exc}")

    # Sort all results by date descending so the report orders newest first within each group
    all_relevant.sort(key=lambda e: e.date, reverse=True)

    return all_relevant, total_filtered
