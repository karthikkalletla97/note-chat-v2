"""Removes personal details from text. Plain patterns, so it can't catch everything (names stay)."""

import re

SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CARD = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<!\w)(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}\b")


def _is_card(number: str) -> bool:
    """The Luhn check that every real card number passes. Keeps order numbers from being hidden."""
    digits = [int(char) for char in reversed(number) if char.isdigit()]
    total = sum(digits[::2]) + sum(sum(divmod(digit * 2, 10)) for digit in digits[1::2])
    return total % 10 == 0


def redact(text: str) -> str:
    """For text going to Claude. It never needs these to do its job."""
    text = SSN.sub("[SSN removed]", text)
    return CARD.sub(lambda m: "[card number removed]" if _is_card(m[0]) else m[0], text)


def redact_for_traces(text: str) -> str:
    """For traces. Also hides emails and phone numbers, which Claude needs but a trace doesn't."""
    return PHONE.sub("[phone removed]", EMAIL.sub("[email removed]", redact(text)))
