import json
import time
from dataclasses import dataclass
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

## Evaluation criteria — score each kept email on four axes

**1. Sender relationship** — Do you likely know this person personally or professionally?
- Colleague, client, friend, or family member → weight priority up
- First-time unknown contact → neutral
- Bot, mailing list, or automated sender → filter out

**2. Content relevance** — Does this email require *your* unique input?
- Specific question or task directed at you, references to shared context → weight up
- Generic announcements or info that could go to anyone → neutral or down

**3. Urgency signals** — Explicit deadlines or time-sensitive language present?
- "urgent", "today", "ASAP", specific date/deadline → P1 candidate
- "when you get a chance", "FYI", no deadline → P2 or P3

**4. Personal interaction quality** — Evidence of a real human-to-human exchange?
- Addresses you by name, references prior conversations, replies to a thread → weight up
- No personal salutation, form-letter structure, unsubscribe link present → weight down or filter

Use the combined picture across all four axes to set the final priority.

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
      "action_description": "<specific action needed, or null>",
      "prioritization_reason": "<one sentence: which axis or signal drove this priority>"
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
                    "prioritization_reason": {"type": "string"},
                },
                "required": [
                    "id", "priority", "sender", "subject",
                    "summary", "action_required", "action_description",
                    "prioritization_reason",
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
    prioritization_reason: Optional[str] = None


def _call_api_with_retry(
    client: anthropic.Anthropic,
    max_retries: int = 3,
    **kwargs,
):
    """Call the streaming API, retrying on transient server errors."""
    for attempt in range(max_retries):
        try:
            with client.messages.stream(**kwargs) as stream:
                return stream.get_final_message()
        except anthropic.APIStatusError as exc:
            if exc.status_code in (429, 500, 502, 503, 529) and attempt < max_retries - 1:
                wait = 2 ** attempt * 5
                print(f"    API {exc.status_code} on attempt {attempt + 1}; retrying in {wait}s…")
                time.sleep(wait)
            else:
                raise
    return None  # unreachable but satisfies type checkers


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
        final = _call_api_with_retry(
            client,
            model="claude-opus-4-7",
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
        )
        if final is None:
            print(f"  Warning: no response for batch {batch_num}, skipping.")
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
                    summary=item["summary"],
                    action_required=item.get("action_required", False),
                    action_description=item.get("action_description"),
                    prioritization_reason=item.get("prioritization_reason"),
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
