"""Pure functions that read a channel post: title lines, hashtags, private data."""

from __future__ import annotations

import re
from typing import List

SUMMARY_LENGTH = 100
MAX_TITLE_LINES = 12
HIDDEN = "[hidden]"

_HASHTAG = re.compile(r"#[\w\-]+")
_URL = re.compile(r"https?://\S+")
_EMAIL = re.compile(r"\S+@\S+\.\S+")
_SECRET_AFTER_WORD = re.compile(
    r"(\b(?:password|pass|token|رمز عبور|رمز|پسورد)(?:\s*[:=：]\s*|\s+(?=[!-~]*\d)))([!-~]{4,})",
    re.IGNORECASE,
)
_LINE_AFTER_EMAIL = re.compile(r"(\S+@\S+\.\S+[ \t]*\n[ \t]*)(?!https?://|#)([!-~]{6,})(?=[ \t]*(?:\n|$))")
_PHONE = re.compile(r"(?<!\d)(?:\+?98|0)?9\d{9}(?!\d)")
_MIXED_TOKEN = re.compile(r"(?<!\S)(?=[!-~]*\d)(?=[!-~]*[A-Za-z])(?!#|https?://|@\w+(?!\S))[!-~]{8,}(?!\S)")
_NOT_A_SECRET = re.compile(
    r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+"
    r"|(?:[\w\-]+\.)+[a-z]{2,}(?:[:/]\S*)?"
    r"|[A-Z][A-Z0-9]+-\d+"
    r"|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",
)


def hashtags(text: str) -> List[str]:
    """Return the distinct hashtags of a text in order, # included.

    Args:
        text: Post text.

    Returns:
        Hashtags as written.
    """
    return list(dict.fromkeys(_HASHTAG.findall(text)))


def hide_passwords(text: str) -> str:
    """Remove anything that looks like a password, for text saved in Jira.

    Support posts usually give an email with the password on the next line.
    Emails, addresses, issue keys and request ids stay, because developers
    need them; the full post is one click away in Telegram.

    Args:
        text: Any message text.

    Returns:
        The text with passwords replaced.
    """
    text = _LINE_AFTER_EMAIL.sub(rf"\1{HIDDEN}", text)
    text = _SECRET_AFTER_WORD.sub(rf"\1{HIDDEN}", text)
    return _MIXED_TOKEN.sub(lambda match: match[0] if _NOT_A_SECRET.fullmatch(match[0]) else HIDDEN, text)


def hide_private_data(text: str) -> str:
    """Remove passwords, emails and phone numbers, for text sent to a model provider.

    Args:
        text: Any message text.

    Returns:
        The text with those parts replaced.
    """
    text = _EMAIL.sub(HIDDEN, hide_passwords(text))
    text = _PHONE.sub(HIDDEN, text)
    return _MIXED_TOKEN.sub(HIDDEN, text)


def title_lines(text: str) -> List[str]:
    """Return the lines that could serve as the issue summary.

    Args:
        text: Post text.

    Returns:
        Lines with hashtags, links and private data removed; lines left with
        fewer than two words are skipped unless nothing else remains.
    """
    cleaned = []
    for line in text.splitlines():
        line = _URL.sub(" ", _HASHTAG.sub(" ", hide_private_data(line))).replace(HIDDEN, " ")
        line = " ".join(line.split()).strip(" -–:،.")
        if any(char.isalpha() for char in line):
            cleaned.append(line)
    sentences = [line for line in cleaned if len(line.split()) > 1]
    return (sentences or cleaned)[:MAX_TITLE_LINES]


def shorten(text: str, length: int = SUMMARY_LENGTH) -> str:
    """Cut a text at a word boundary.

    Args:
        text: Text to shorten.
        length: Longest result.

    Returns:
        The text, with an ellipsis when it was cut.
    """
    if len(text) <= length:
        return text
    cut = text[: length - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut) + "…"
