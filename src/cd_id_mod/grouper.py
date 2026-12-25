"""Chronological scene and speaker grouping for Crimson Desert dialogue tables."""

from __future__ import annotations

import re
from dataclasses import dataclass

_SPEAKER_RE = re.compile(
    r"^(?P<scene>.+?)_(?P<speaker>(?:dlc_)?(?:player|npc_\d+|boss_\d+|enemytarget\d+|globalgametrack|narrator|system))_(?P<seq>\d+)$",
    re.IGNORECASE,
)
_TRAILING_NUM_RE = re.compile(r"^(?P<prefix>.+?)_(?P<seq>\d+)$")


@dataclass(frozen=True)
class ParsedKey:
    scene_id: str
    speaker: str
    seq_num: int


@dataclass(frozen=True)
class BatchItem:
    table_name: str
    tag: int
    key: str
    scene_id: str
    speaker: str
    seq_num: int
    source_en: str


@dataclass(frozen=True)
class SceneBatch:
    batch_id: str
    table_name: str
    items: list[BatchItem]
    context_before: list[tuple[str, str, str]]  # (speaker, key, source_en)

    @property
    def word_count(self) -> int:
        return sum(len(it.source_en.split()) for it in self.items)


def parse_dialogue_key(table_name: str, key: str) -> ParsedKey:
    if key.isdigit():
        num = int(key)
        bucket = num // 10_000_000_000
        return ParsedKey(scene_id=f"{table_name}:num:{bucket}", speaker="", seq_num=num)

    m = _SPEAKER_RE.match(key)
    if m:
        return ParsedKey(
            scene_id=m.group("scene").lower(),
            speaker=m.group("speaker").lower(),
            seq_num=int(m.group("seq")),
        )

    m2 = _TRAILING_NUM_RE.match(key)
    if m2:
        return ParsedKey(
            scene_id=m2.group("prefix").lower(),
            speaker="",
            seq_num=int(m2.group("seq")),
        )

    return ParsedKey(scene_id=key.lower(), speaker="", seq_num=0)


def group_into_batches(
    table_name: str,
    rows: list[tuple[int, str, str]],  # (tag, key, source_en)
    *,
    max_items: int = 220,
    max_words: int = 2400,
    overlap_lines: int = 3,
    batch_prefix: str | None = None,
) -> list[SceneBatch]:
    """Group unsorted table rows into chronological scene-aware batches."""
    scenes: dict[str, list[BatchItem]] = {}
    for tag, key, source_en in rows:
        pk = parse_dialogue_key(table_name, key)
        item = BatchItem(
            table_name=table_name,
            tag=tag,
            key=key,
            scene_id=pk.scene_id,
            speaker=pk.speaker,
            seq_num=pk.seq_num,
            source_en=source_en,
        )
        scenes.setdefault(pk.scene_id, []).append(item)

    ordered_scenes: list[tuple[str, list[BatchItem]]] = []
    for sid in sorted(scenes):
        items = sorted(scenes[sid], key=lambda x: (x.seq_num, x.key))
        ordered_scenes.append((sid, items))

    prefix = batch_prefix or table_name.removesuffix(".paloc")
    batches: list[SceneBatch] = []
    cur_items: list[BatchItem] = []
    cur_words = 0

    def flush(ctx: list[tuple[str, str, str]] | None = None) -> None:
        nonlocal cur_items, cur_words
        if not cur_items:
            return
        bid = f"{prefix}_{len(batches) + 1:04d}"
        batches.append(
            SceneBatch(
                batch_id=bid,
                table_name=table_name,
                items=cur_items,
                context_before=ctx or [],
            )
        )
        cur_items = []
        cur_words = 0

    for _sid, scene_items in ordered_scenes:
        scene_words = sum(len(x.source_en.split()) for x in scene_items)
        if len(scene_items) > max_items or scene_words > max_words:
            flush()
            # Split oversized scene cleanly with trailing read-only context overlap
            idx = 0
            while idx < len(scene_items):
                chunk: list[BatchItem] = []
                w = 0
                ctx = [
                    (x.speaker, x.key, x.source_en)
                    for x in scene_items[max(0, idx - overlap_lines) : idx]
                ]
                while idx < len(scene_items):
                    it = scene_items[idx]
                    iw = len(it.source_en.split())
                    if chunk and (len(chunk) >= max_items or w + iw > max_words):
                        break
                    chunk.append(it)
                    w += iw
                    idx += 1
                bid = f"{prefix}_{len(batches) + 1:04d}"
                batches.append(
                    SceneBatch(
                        batch_id=bid,
                        table_name=table_name,
                        items=chunk,
                        context_before=ctx,
                    )
                )
            continue

        if cur_items and (len(cur_items) + len(scene_items) > max_items or cur_words + scene_words > max_words):
            flush()
        cur_items.extend(scene_items)
        cur_words += scene_words

    flush()
    return batches
