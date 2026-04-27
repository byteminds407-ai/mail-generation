import re
from datetime import date, timedelta

HIGH_KEYWORDS = [
    "urgent", "asap", "immediately", "critical", "deadline",
    "today", "tonight", "emergency", "right away", "priority",
    "important", "must", "required", "mandatory",
]
MEDIUM_KEYWORDS = [
    "please", "kindly", "submit", "complete", "review",
    "update", "meeting", "attend", "send", "prepare",
    "schedule", "confirm", "need", "should", "would",
]
ACTION_KEYWORDS = [
    "submit", "complete", "send", "review", "attend", "prepare",
    "update", "schedule", "confirm", "finish", "call", "email",
    "share", "fix", "check", "approve", "provide", "ensure",
    "upload", "download", "register", "fill", "sign", "verify",
    "inform", "notify", "coordinate", "discuss", "present", "deliver",
]
HIGH_PRIORITY_SENDERS = [
    "boss", "professor", "prof", "manager", "director", "hr",
    "admin", "principal", "head", "dean", "ceo", "cto",
]

DATE_PATTERN = re.compile(
    r"(?i)(by|before|due|on|until)\s+"
    r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
    r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|"
    r"nov(?:ember)?|dec(?:ember)?|"
    r"tomorrow|today|tonight|eod|eow|"
    r"\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)"
)

WEEKDAY_MAP = {
    "monday": 0, "tuesday": 1, "wednesday": 2,
    "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
}


def extract_tasks(subject: str, body: str, sender: str, user_id: int, email_id: int) -> list:
    subject = subject or ""
    body = body or ""
    full_text = (subject + " " + body).lower()
    combined = subject + ". " + body
    sentences = re.split(r"[.!?\n]+", combined)
    tasks = []

    for sentence in sentences:
        s = sentence.strip()
        if len(s) < 10:
            continue
        lower = s.lower()
        if any(kw in lower for kw in ACTION_KEYWORDS):
            title = s[:150] + "..." if len(s) > 150 else s
            title = title[0].upper() + title[1:] if title else title
            tasks.append(_build_task(title, lower, full_text, sender, user_id, email_id))

    if not tasks and subject.strip():
        if any(kw in subject.lower() for kw in ACTION_KEYWORDS):
            tasks.append(_build_task(
                subject[0].upper() + subject[1:],
                subject.lower(), full_text, sender, user_id, email_id
            ))
    return tasks


def _build_task(title, sentence_lower, full_text, sender, user_id, email_id):
    return {
        "user_id":  user_id,
        "email_id": email_id,
        "title":    title,
        "sender":   (sender or "Unknown").strip(),
        "priority": _compute_priority(sentence_lower, full_text, sender),
        "deadline": _extract_deadline(sentence_lower),
        "is_done":  False,
    }


def _compute_priority(sentence, full_text, sender):
    score = 0
    for kw in HIGH_KEYWORDS:
        if kw in sentence or kw in full_text:
            score += 3
    for kw in MEDIUM_KEYWORDS:
        if kw in sentence:
            score += 1
    if sender:
        sl = sender.lower()
        if any(s in sl for s in HIGH_PRIORITY_SENDERS):
            score += 3
    if DATE_PATTERN.search(sentence):
        score += 2
    if score >= 6:
        return "HIGH"
    if score >= 2:
        return "MEDIUM"
    return "LOW"


def _extract_deadline(text):
    m = DATE_PATTERN.search(text)
    if not m:
        return None
    raw = m.group(2).lower().strip()
    today = date.today()

    if raw in ("today", "tonight", "eod"):
        return today.isoformat()
    if raw == "tomorrow":
        return (today + timedelta(days=1)).isoformat()
    if raw == "eow":
        days_ahead = (4 - today.weekday()) % 7
        return (today + timedelta(days=days_ahead or 7)).isoformat()
    if raw in WEEKDAY_MAP:
        target = WEEKDAY_MAP[raw]
        days_ahead = (target - today.weekday()) % 7 or 7
        return (today + timedelta(days=days_ahead)).isoformat()
    try:
        parts = re.split(r"[/-]", raw)
        if len(parts) >= 2:
            month, day = int(parts[0]), int(parts[1])
            year = int(parts[2]) if len(parts) == 3 else today.year
            if year < 100:
                year += 2000
            return date(year, month, day).isoformat()
    except Exception:
        pass
    return None
