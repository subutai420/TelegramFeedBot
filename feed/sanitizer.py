"""XML sanitization — removes invalid characters before parsing."""

import re
import structlog

log = structlog.get_logger()

# XML 1.0 valid character ranges
_XML10_VALID = re.compile(
    r"[^\x09\x0A\x0D\x20-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]"
)

# Collapse multiple whitespace into one space
_MULTI_SPACE = re.compile(r"[ \t\r\n]+")


def sanitize_xml_bytes(data: bytes) -> bytes:
    """Remove invalid XML 1.0 characters from raw feed bytes.

    Args:
        data: Raw feed bytes.

    Returns:
        Sanitized bytes safe for lxml parsing.
    """
    try:
        text = data.decode("utf-8", errors="replace")
    except Exception:
        text = data.decode("latin-1", errors="replace")

    original_len = len(text)
    text = _XML10_VALID.sub("", text)
    removed = original_len - len(text)

    if removed:
        log.warning("sanitizer_removed_chars", count=removed)

    return text.encode("utf-8")


def sanitize_text(value: str) -> str:
    """Normalize whitespace in a text value.

    Args:
        value: Input string.

    Returns:
        String with collapsed and trimmed whitespace.
    """
    return _MULTI_SPACE.sub(" ", value).strip()
