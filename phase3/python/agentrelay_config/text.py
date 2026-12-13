"""Sanitising provider-originated or user-originated display text."""

import unicodedata


def clean_text(value, limit=200):
    """Drop control and bidirectional/format characters, collapse whitespace, cap the length."""
    if not isinstance(value, str):
        raise ValueError("Text expected")
    kept = []
    for char in value:
        category = unicodedata.category(char)
        if category in {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}:
            kept.append(" ")  # newlines, bidi overrides and zero-width characters become spaces
        else:
            kept.append(char)
    return " ".join("".join(kept).split())[:limit]
