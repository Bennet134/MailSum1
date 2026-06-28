import html
import imaplib
import email as email_lib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.header import decode_header
from email.utils import parsedate_to_datetime, getaddresses


@dataclass
class EmailMessage:
    id: str
    sender: str
    subject: str
    date: datetime
    body_preview: str
    is_reply: bool = False         # True when In-Reply-To / References header is present
    recipient_type: str = "unknown"  # "to" | "cc" | "unknown"


def _decode_header(value: str) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded = []
    for text, charset in parts:
        if isinstance(text, bytes):
            decoded.append(text.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(str(text))
    return " ".join(decoded).strip()


def _strip_html(text: str) -> str:
    text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_body(msg: email_lib.message.Message, max_chars: int = 800) -> str:
    text = ""

    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            cd = str(part.get("Content-Disposition", ""))
            if ct == "text/plain" and "attachment" not in cd:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    text = payload.decode(charset, errors="replace")
                    break
        if not text:
            for part in msg.walk():
                ct = part.get_content_type()
                cd = str(part.get("Content-Disposition", ""))
                if ct == "text/html" and "attachment" not in cd:
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or "utf-8"
                        text = _strip_html(payload.decode(charset, errors="replace"))
                        break
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            raw = payload.decode(charset, errors="replace")
            text = _strip_html(raw) if msg.get_content_type() == "text/html" else raw

    text = re.sub(r"\r\n|\r", "\n", text)
    lines = [line for line in text.split("\n") if not line.startswith(">")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()

    return text[:max_chars]


def _extract_addrs(header_value: str) -> list[str]:
    return [addr.lower() for _, addr in getaddresses([header_value]) if addr]


def fetch_emails(
    host: str,
    username: str,
    password: str,
    port: int = 993,
    mailbox: str = "INBOX",
    days: int = 14,
) -> list[EmailMessage]:
    cutoff = datetime.now() - timedelta(days=days)
    since_date = cutoff.strftime("%d-%b-%Y")
    messages: list[EmailMessage] = []
    user_lower = username.lower()

    with imaplib.IMAP4_SSL(host, port) as imap:
        imap.login(username, password)
        imap.select(mailbox, readonly=True)

        status, data = imap.search(None, f'SINCE "{since_date}"')
        if status != "OK" or not data[0]:
            return messages

        for msg_id in data[0].split():
            try:
                status, msg_data = imap.fetch(msg_id, "(RFC822)")
                if status != "OK" or not msg_data or msg_data[0] is None:
                    continue

                msg = email_lib.message_from_bytes(msg_data[0][1])

                date_raw = msg.get("Date", "")
                try:
                    msg_date = parsedate_to_datetime(date_raw)
                except Exception:
                    msg_date = datetime.now()

                # Thread detection: reply headers indicate an ongoing conversation
                is_reply = bool(msg.get("In-Reply-To") or msg.get("References"))

                # Recipient type: direct address carries higher personal relevance than CC
                to_addrs = _extract_addrs(msg.get("To", ""))
                cc_addrs = _extract_addrs(msg.get("Cc", ""))
                if any(user_lower in addr for addr in to_addrs):
                    recipient_type = "to"
                elif any(user_lower in addr for addr in cc_addrs):
                    recipient_type = "cc"
                else:
                    recipient_type = "unknown"

                messages.append(EmailMessage(
                    id=msg_id.decode(),
                    sender=_decode_header(msg.get("From", "")),
                    subject=_decode_header(msg.get("Subject", "(no subject)")),
                    date=msg_date,
                    body_preview=_extract_body(msg),
                    is_reply=is_reply,
                    recipient_type=recipient_type,
                ))
            except Exception as exc:
                print(f"  Warning: skipped email {msg_id}: {exc}")

    return messages
