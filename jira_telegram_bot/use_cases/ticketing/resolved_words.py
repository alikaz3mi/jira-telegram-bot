"""Recognises the messages that say "solved" and nothing else."""

from __future__ import annotations

import re

APPROVING_EMOJI = ("👍", "🙏", "✅")

_EMOJI_PARTS = re.compile("[\ufe0f\u200d\U0001f3fb-\U0001f3ff\\s]")
_SPACES = re.compile(r"[\s\u200c\u200f]+")
_LETTERS = str.maketrans({"ي": "ی", "ك": "ک"})
_CORE = (
    r"(?:(?:حل|رفع|درست|برطرف|فیکس|انجام|اوکی|اوکیه|ok) (?:شد|شده|شدش|شده است|شده بود|گردید)|fixed|done|resolved|solved)"
)
_FILLER = (
    r"(?:سلام|بله|بلی|آره|اره|خب|دیگه|دیگر|الان|همین الان|مشکل|مشکلش|این|این مورد|مورد|تیکت|هم|کامل|کاملا|"
    r"خداروشکر|خدا رو شکر|خیلی|ممنون|ممنونم|مرسی|متشکرم|تشکر|سپاس|با تشکر|thanks|thank you|it is|is|issue)"
)
_ONLY_SOLVED = re.compile(rf"(?:{_FILLER} )*{_CORE}(?: (?:{_FILLER}|{_CORE}))*", re.IGNORECASE)
_MENTIONS_SOLVED = re.compile(rf"(?<!\w){_CORE}(?!\w)", re.IGNORECASE)


def is_approving_emoji(text: str) -> bool:
    """Return whether a message is nothing but thumbs up, thanks or a check mark.

    Args:
        text: The message, or the emoji of a reaction.

    Returns:
        True for one or more such emoji, whatever their skin tone.
    """
    rest = _EMOJI_PARTS.sub("", text)
    return bool(rest) and all(character in APPROVING_EMOJI for character in rest)


def says_resolved(text: str) -> bool:
    """Return whether the whole message says that it is solved.

    A question, a condition or a "but" leaves words over, so it does not count.

    Args:
        text: The message.

    Returns:
        True for «حل شد» and the like, with greetings and thanks around it.
    """
    return "?" not in text and "؟" not in text and bool(_ONLY_SOLVED.fullmatch(_plain(text)))


def mentions_resolved(text: str) -> bool:
    """Return whether "solved" occurs in a longer message, whose meaning the model has to judge.

    Args:
        text: The message.

    Returns:
        True when one of the words occurs.
    """
    return bool(_MENTIONS_SOLVED.search(_plain(text)))


def _plain(text: str) -> str:
    """Reduce a message to its words, one space apart."""
    words = re.sub(r"[^\w\s\u200c]|_", " ", text.translate(_LETTERS))
    return _SPACES.sub(" ", words).strip()
