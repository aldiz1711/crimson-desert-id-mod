"""Validation tests for the NexusMods publishing kit (copy, BBCode, metadata, and media)."""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
KIT_DIR = REPO_ROOT / "docs" / "nexusmods"
META_PATH = KIT_DIR / "metadata.json"
BBCODE_PATH = KIT_DIR / "description.bbcode"

_BBCODE_TAG_RE = re.compile(r"\[(/?)(b|i|u|size|color|center|url|list|spoiler|code)(?:=[^\]]*)?\]", re.IGNORECASE)
_MAX_IMAGE_BYTES = 2 * 1024 * 1024


def _image_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        w, h = struct.unpack_from(">II", data, 16)
        return w, h
    if data.startswith(b"\xff\xd8"):
        pos = 2
        while pos < len(data):
            while pos < len(data) and data[pos] == 0xFF:
                pos += 1
            if pos >= len(data):
                break
            marker = data[pos]
            pos += 1
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack_from(">HH", data, pos + 3)
                return w, h
            if pos + 2 > len(data):
                break
            seg_len = struct.unpack_from(">H", data, pos)[0]
            pos += seg_len
    raise AssertionError(f"Unsupported or corrupt image format: {path}")


def test_nexusmods_metadata_limits_and_references() -> None:
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert 10 <= len(meta["mod_name"]) <= 120
    assert 40 <= len(meta["short_description"]) <= 350
    assert meta["game"] == "Crimson Desert"
    assert meta["language"] == "Indonesian"
    assert any(req["nexus_mod_id"] == 207 for req in meta["requirements"])

    slots = [f["slot"] for f in meta["files"]]
    assert slots.count("main") == 1
    assert len(slots) == 3
    for item in meta["files"]:
        assert item["archive"].endswith(".zip")
        assert item["version"] == meta["version"]


def test_nexusmods_bbcode_tags_balanced_and_clean() -> None:
    text = BBCODE_PATH.read_text(encoding="utf-8")
    assert "73.536" in text
    assert "73,536" in text
    assert "https://www.nexusmods.com/crimsondesert/mods/207" in text
    assert "https://github.com/aldiz1711/crimson-desert-id-mod" in text

    stack: list[str] = []
    for closing, tag in _BBCODE_TAG_RE.findall(text):
        t = tag.lower()
        if closing:
            assert stack and stack[-1] == t, f"Mismatched closing [/{t}] (stack={stack})"
            stack.pop()
        else:
            stack.append(t)
    assert not stack, f"Unclosed BBCode tags: {stack}"


def test_nexusmods_media_assets_dimensions_and_size() -> None:
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert len(meta["media"]) >= 4
    for entry in meta["media"]:
        img = REPO_ROOT / entry["path"]
        assert img.is_file(), f"Missing NexusMods media asset: {entry['path']}"
        size = img.stat().st_size
        assert 0 < size <= _MAX_IMAGE_BYTES, f"{entry['path']} size {size} exceeds 2 MB limit"
        w, h = _image_dimensions(img)
        assert w >= 1280 and h >= 720, f"{entry['path']} dimensions {w}x{h} below 1280x720"
        if entry["role"] == "cover":
            ratio = w / h
            assert abs(ratio - (16 / 9)) < 0.02, f"Cover banner aspect ratio {ratio:.3f} is not 16:9"
