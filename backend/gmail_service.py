import base64
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


def fetch_emails(access_token: str, max_results: int = 25) -> list:
    """Fetch recent unread emails from Gmail using the user's OAuth access token."""
    creds = Credentials(token=access_token)
    service = build("gmail", "v1", credentials=creds)

    result = service.users().messages().list(
        userId="me",
        maxResults=max_results,
        q="is:unread category:primary"
    ).execute()

    messages = result.get("messages", [])
    emails = []

    for msg in messages:
        try:
            full = service.users().messages().get(
                userId="me",
                id=msg["id"],
                format="full"
            ).execute()

            email_data = {"id": full["id"]}
            headers = full.get("payload", {}).get("headers", [])
            for h in headers:
                if h["name"] == "Subject":
                    email_data["subject"] = h["value"]
                elif h["name"] == "From":
                    email_data["sender"] = h["value"]
                elif h["name"] == "Date":
                    email_data["date"] = h["value"]

            email_data["body"] = _extract_body(full.get("payload", {}))
            emails.append(email_data)
        except Exception as e:
            print(f"Skipping email {msg['id']}: {e}")

    return emails


def _extract_body(part: dict) -> str:
    if not part:
        return ""
    body_data = part.get("body", {}).get("data")
    if body_data:
        try:
            decoded = base64.urlsafe_b64decode(body_data).decode("utf-8", errors="replace")
            mime = part.get("mimeType", "")
            if "html" in mime:
                import re
                decoded = re.sub(r"<[^>]+>", " ", decoded)
                decoded = re.sub(r"\s+", " ", decoded).strip()
            return decoded
        except Exception:
            return ""

    sub_parts = part.get("parts", [])
    for p in sub_parts:
        if p.get("mimeType") == "text/plain":
            body = _extract_body(p)
            if body:
                return body
    for p in sub_parts:
        body = _extract_body(p)
        if body:
            return body
    return ""
