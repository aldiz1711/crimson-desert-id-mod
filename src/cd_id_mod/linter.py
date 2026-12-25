"""Deterministic quality and token linter for Bahasa Indonesia localization entries."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from cd_id_mod.tokens import validate_tokens

Severity = Literal["error", "warn"]

_STUTTER_RE = re.compile(r"\b([a-zA-Z]{2,})[ \t]+\1\b", re.IGNORECASE)
_EN_FUNCTION_WORDS = frozenset(
    {
        "the",
        "and",
        "with",
        "that",
        "this",
        "from",
        "have",
        "would",
        "could",
        "should",
        "their",
        "there",
        "where",
        "which",
        "about",
        "because",
        "before",
        "through",
        "without",
        "between",
        "you're",
        "don't",
        "won't",
        "can't",
        "didn't",
        "wasn't",
        "they're",
    }
)
_WORD_RE = re.compile(r"[A-Za-z']+")
_TOKEN_STRIP_RE = re.compile(r"\{[^}]+\}|<[^>]+>")


@dataclass(frozen=True)
class Glossary:
    keep_nouns: tuple[str, ...]
    terms: dict[str, str]
    forbidden_substrings: tuple[str, ...]


@dataclass(frozen=True)
class LintFinding:
    table_name: str
    key: str
    rule: str
    severity: Severity
    detail: str


def load_glossary(path: Path) -> Glossary:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    keep = tuple(data.get("proper_nouns", {}).get("keep", []))
    terms = {str(k): str(v) for k, v in data.get("terms", {}).items()}
    forbidden = tuple(data.get("forbidden", {}).get("substrings", []))
    return Glossary(keep_nouns=keep, terms=terms, forbidden_substrings=forbidden)


_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)


def _strip_tokens(text: str) -> str:
    no_br = _BR_RE.sub("\n", text)
    return _TOKEN_STRIP_RE.sub(" ", no_br).strip()


def lint_entry(
    table_name: str,
    key: str,
    source_en: str,
    target_id: str | None,
    glossary: Glossary,
) -> list[LintFinding]:
    findings: list[LintFinding] = []
    if target_id is None:
        findings.append(LintFinding(table_name, key, "missing_translation", "error", "target_id is None"))
        return findings

    for err in validate_tokens(source_en, target_id):
        findings.append(LintFinding(table_name, key, "token_integrity", "error", err))

    for bad in glossary.forbidden_substrings:
        if bad in target_id and bad not in source_en:
            findings.append(LintFinding(table_name, key, "forbidden_marker", "error", f"contains '{bad}'"))

    src_plain = _strip_tokens(source_en)
    dst_plain = _strip_tokens(target_id)
    src_words = _WORD_RE.findall(src_plain)
    dst_words = _WORD_RE.findall(dst_plain)

    if len(src_words) >= 5 and dst_plain.strip().lower() == src_plain.strip().lower():
        findings.append(LintFinding(table_name, key, "untranslated_copy", "error", "identical to English source"))

    if len(src_plain) >= 35:
        ratio = len(dst_plain) / max(1, len(src_plain))
        if ratio < 0.25:
            findings.append(
                LintFinding(table_name, key, "truncation_risk", "warn", f"target too short (ratio={ratio:.2f})")
            )
        elif ratio > 2.6:
            findings.append(
                LintFinding(table_name, key, "bloat_risk", "warn", f"target too long (ratio={ratio:.2f})")
            )

    for noun in glossary.keep_nouns:
        if re.search(rf"\b{re.escape(noun)}\b", src_plain) and not re.search(
            rf"\b{re.escape(noun)}\b", dst_plain, re.IGNORECASE
        ):
            findings.append(
                LintFinding(table_name, key, "proper_noun_dropped", "warn", f"proper noun '{noun}' missing")
            )

    stutter = _STUTTER_RE.search(dst_plain)
    if stutter:
        word = stutter.group(1).lower()
        # Allow valid Indonesian reduplications only when hyphenated; space-separated repeats are suspicious
        if word not in {"ha", "he", "ho", "hi", "eh", "oh", "ah", "hm", "hmm", "no", "la"}:
            findings.append(
                LintFinding(table_name, key, "repeated_word", "warn", f"repeated word '{stutter.group(0)}'")
            )

    if len(dst_words) >= 8:
        en_hits = sum(1 for w in dst_words if w.lower() in _EN_FUNCTION_WORDS)
        if en_hits >= 4 and (en_hits / len(dst_words)) >= 0.35:
            findings.append(
                LintFinding(
                    table_name,
                    key,
                    "english_leak",
                    "error",
                    f"high English function-word ratio ({en_hits}/{len(dst_words)})",
                )
            )

    return findings


def lint_batch_records(
    table_name: str,
    records: list[tuple[str, str, str | None]],  # (key, source_en, target_id)
    glossary: Glossary,
) -> list[LintFinding]:
    out: list[LintFinding] = []
    for key, src, dst in records:
        out.extend(lint_entry(table_name, key, src, dst, glossary))
    return out
