"""Strict protected-token extraction and validation for Crimson Desert strings."""

from __future__ import annotations

import re
from collections import Counter

_BRACE_RE = re.compile(r"\{[^}]+\}")
_ANGLE_TAG_RE = re.compile(r"<[^>]+>")
_PCT_RE = re.compile(r"(?:%%|%[0-9]*#|%[0-9]+|%[a-zA-Z])")


def _brace_namespace(token: str) -> str:
    """Return the immutable prefix of a brace token before any '#Label' suffix."""
    inner = token[1:-1]
    if "#" in inner:
        return "{" + inner.split("#", 1)[0] + "#}"
    return token


def extract_protected_tokens(text: str) -> dict[str, Counter[str]]:
    braces = Counter(_brace_namespace(m) for m in _BRACE_RE.findall(text))
    tags = Counter(_ANGLE_TAG_RE.findall(text))
    pcts = Counter(_PCT_RE.findall(text))
    return {"braces": braces, "tags": tags, "pcts": pcts}


def validate_tokens(source_en: str, target_id: str) -> list[str]:
    """Return a list of token-integrity errors between source_en and target_id."""
    errors: list[str] = []

    if source_en == "[EMPTY]":
        if target_id != "[EMPTY]":
            errors.append("source is [EMPTY] but target is not [EMPTY]")
        return errors

    if not target_id or not target_id.strip():
        errors.append("target translation is empty")
        return errors

    if "\x00" in target_id:
        errors.append("target contains NUL byte")

    src_tok = extract_protected_tokens(source_en)
    dst_tok = extract_protected_tokens(target_id)

    for kind in ("braces", "tags", "pcts"):
        if src_tok[kind] != dst_tok[kind]:
            missing = src_tok[kind] - dst_tok[kind]
            extra = dst_tok[kind] - src_tok[kind]
            parts: list[str] = []
            if missing:
                parts.append(f"missing={dict(missing)}")
            if extra:
                parts.append(f"extra={dict(extra)}")
            errors.append(f"{kind} mismatch ({', '.join(parts)})")

    if target_id.count("{") != target_id.count("}"):
        errors.append("unbalanced curly braces in target")

    return errors
