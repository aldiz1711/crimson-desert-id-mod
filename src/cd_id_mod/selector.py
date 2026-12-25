"""Deterministic row-level selector separating gameplay hints from pure UI/item labels."""

from __future__ import annotations

import json
import re
from pathlib import Path

_ACRONYM_DOT_RE = re.compile(r"^(?:[A-Z]\.){2,}[A-Z]?$")
_ABBREV_RE = re.compile(r"\b(?:(?:[A-Z]\.){2,}|Lv\.|St\.|Mr\.|Mrs\.|Ms\.|Dr\.|No\.|Mk\.|vs\.)", re.IGNORECASE)
_CONTROL_TOKEN_RE = re.compile(r"\{(?:Key|key|Interaction):[^}]+\}")
_PARAM_TOKEN_RE = re.compile(r"\{(?:\|?Param\d+\|?|RepeatTick)\}")
_CRAFTING_HEADER_RE = re.compile(r"^\[(?:Crafting Method|Recipe)\]", re.IGNORECASE)
_QUEST_VERB_RE = re.compile(
    r"^(?:Talk|Speak|Find|Defeat|Ask|Go|Search|Check|Investigate|Collect|Deliver|Follow|Meet|"
    r"Protect|Destroy|Help|Explore|Return|Escort|Enter|Use|Open|Read|Bring|Reach|Clear|"
    r"Eliminate|Rescue|Report|Inspect|Listen|Watch|Track|Chase|Capture|Climb|Activate|"
    r"Unlock|Break|Light|Ring|Solve|Craft|Cook|Give|Show|Tell|Wait|Survive|Escape|Stop|"
    r"Prevent|Free|Save|Gather|Hunt|Kill|Slay|Beat|Win|Complete|Learn|Acquire|Obtain|"
    r"Get|Take|Place|Put|Move|Push|Pull|Carry|Ride|Sail|Swim|Fly|Jump|Shoot|Hit|Strike|"
    r"Block|Parry|Dodge|Head|Look|Prepare|Start|Continue|Finish|Claim|Cleanse|Build|"
    r"Repair|Restore|Investigate|Confront|Subdue|Drive|Lure|Catch|Feed|Tame|Steal|Buy|"
    r"Sell|Trade|Visit|Cross|Descend|Ascend|Locate|Discover|Uncover|Examine|Remove|"
    r"Extinguish|Ignite|Ring|Play|Summon|Seal|Unseal|Purify|Weaken|Disable|Sabotage|"
    r"Infiltrate|Sneak|Hide|Flee|Retreat|Defend|Guard|Hold|Secure|Reclaim|Liberate|"
    r"Recruit|Convince|Persuade|Interrogate|Question|Inform|Warn|Notify|Deliver|Hand|"
    r"Pass|Throw|Drop|Equip|Unequip|Drink|Eat|Rest|Sleep|Camp|Fish|Mine|Chop|Log|Dig|"
    r"Harvest|Plant|Water|Brew|Forge|Smelt|Sew|Weave|Carve|Paint|Draw|Write|Sign|Pay|"
    r"Bribe|Bet|Play|Race|Duel|Spar|Train|Practice|Test|Try|Prove|Verify|Confirm|Check)\b"
)
_DEV_NOISE_RE = re.compile(
    r"(?:Mise-en-scene|Debugging\s+Circular|Schedule\s*-|Encounter\s+Intrusion)",
    re.IGNORECASE,
)


def _strip_braces_and_tags(text: str) -> str:
    return re.sub(r"\{[^}]+\}|<[^>]+>", " ", text).strip()


def _has_real_sentence_punct(text: str) -> bool:
    plain = _ABBREV_RE.sub("ABBR", _strip_braces_and_tags(text))
    if not plain:
        return False
    if any(sep in plain for sep in (". ", "! ", "? ", "\n")):
        return True
    trimmed = plain.rstrip('"\')]}')
    if not trimmed:
        return False
    if trimmed[-1] in ("!", "?"):
        return True
    if trimmed.endswith("."):
        words = trimmed.split()
        if len(trimmed) <= 2:
            return False
        if words and _ACRONYM_DOT_RE.match(words[-1]):
            return False
        return len(words) >= 2
    return False


def _word_count(text: str) -> int:
    return len(_strip_braces_and_tags(text).split())


def should_translate(policy: str, text: str) -> bool:
    """Return True if a row should be translated under the given table policy."""
    stripped = text.strip()
    if not stripped or stripped == "[EMPTY]":
        return False
    if policy == "all":
        return True
    if _DEV_NOISE_RE.search(stripped):
        return False

    has_ctrl = bool(_CONTROL_TOKEN_RE.search(stripped))
    has_br = "<br/>" in stripped or "<br>" in stripped.lower()
    has_sent = _has_real_sentence_punct(stripped)
    wc = _word_count(stripped)

    if policy == "hints_gameadvice":
        return has_ctrl or has_br or has_sent or wc >= 4

    if policy == "hints_ui":
        # Keep pure menu labels, item labels, and acronyms in English; translate tutorials and pop-up explanations
        if has_ctrl or has_br:
            return True
        return has_sent and wc >= 4

    if policy == "hints_pattern":
        # Translate combat combo prompts, parameterized effect rules, and descriptive sentences
        if has_ctrl or has_br or has_sent or _PARAM_TOKEN_RE.search(stripped):
            return True
        return wc >= 5

    if policy == "hints_lookat":
        # Sealed Artifact riddles and location hints always use <br/> or sentence punctuation; body parts do not
        return has_br or has_sent

    if policy == "hints_localstring":
        # Mission steps, action warnings, and interactive hints have control tokens, line breaks, or sentence punctuation
        if has_ctrl or has_br:
            return True
        if "%0" in stripped or "%1" in stripped:
            return True
        return has_sent

    if policy == "hints_quest":
        # Quest summaries/descriptions + action-verb HUD objectives; skip short noun/location/schedule tags
        if has_ctrl or has_br or has_sent:
            return True
        return bool(_QUEST_VERB_RE.match(stripped)) and wc >= 2

    if policy == "hints_knowledge_mechanics":
        # Skill usage tutorials ({Key:...}), crafting instructions, and combat mechanic sentences
        if has_ctrl or _CRAFTING_HEADER_RE.match(stripped):
            return True
        return has_sent and (
            "{Static" in stripped
            or "{static" in stripped
            or "Super Armor" in stripped
            or "damage" in stripped.lower()
            or "stamina" in stripped.lower()
            or "guard" in stripped.lower()
            or "attack" in stripped.lower()
        )

    if policy == "hints_knowledge_codex":
        # Mechanics + full codex/lore prose paragraphs; keep short item/place/skill titles in English
        if has_ctrl or has_br or _CRAFTING_HEADER_RE.match(stripped):
            return True
        return has_sent and wc >= 5

    if policy == "hints_globalgameevent":
        return has_sent or has_br or wc >= 4

    raise ValueError(f"Unknown row policy: {policy}")


def load_scope_policies(scope_path: Path) -> dict[str, str]:
    """Load table -> policy mapping from either list-form or dict-form scope JSON."""
    data = json.loads(scope_path.read_text(encoding="utf-8"))
    tables = data.get("tables")
    if isinstance(tables, list) and all(isinstance(x, str) for x in tables):
        return {t: "all" for t in tables}
    if isinstance(tables, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in tables.items()):
        return dict(tables)
    raise ValueError(f"Invalid scope file: {scope_path}")
