"""Minimize public news text before it is written to local history."""

import re

# Keep news text only. Drop offers, credential dumps, contact details, linked payloads and code.
SKIP = re.compile(
    r"(?i)password\s*[:=]|private key|seed phrase|api[_ -]?key|bearer\s|access[_ -]?token|"
    r"@[\w.]{2,}\.[a-z]{2,}:|for sale|combo.?list|stealer logs|buy now|dm me|contact me|"
    r"(?<!\w)(?:curl|wget|powershell|mshta|cmd\.exe|eval|exec)\s|<script|\.onion\b|"
    r"[a-z0-9+/]{55,}|t\.me/\+|joinchat/|-----BEGIN"
)
MASK = re.compile(
    r"(?i)(?:https?://|www\.|t\.me/)\S+|[\w.+-]+@[\w.-]+|@\w+|"
    r"\b(?:\d{1,3}\.){3}\d{1,3}\b|\b[\da-f]{20,}\b|"
    r"(?:\+?\d[\s().-]*){9,}|(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?"
)


def clean(value):
    if len(value) > 3500 or SKIP.search(value):
        return ""
    text = " ".join(MASK.sub("[redacted]", value).split())
    if sum(c.isalpha() for c in text.replace("[redacted]", "")) < 32:
        return ""
    return text[:1600]
