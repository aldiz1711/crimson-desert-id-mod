"""Validation tests for the NexusMods publishing kit (copy, BBCode, metadata, and media)."""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path

from cd_id_mod import __version__

REPO_ROOT = Path(__file__).resolve().parents[1]
KIT_DIR = REPO_ROOT / "docs" / "nexusmods"
META_PATH = KIT_DIR / "metadata.json"
BBCODE_PATH = KIT_DIR / "description.bbcode"

_BBCODE_TAG_RE = re.compile(
    r"\[(?:(?P<close>/)(?P<cname>b|i|u|size|color|center|url|list|spoiler|code)|"
    r"(?P<oname>b|i|u|size|color|center|url|list|spoiler|code)(?:=[^\]]*)?)\]",
    re.IGNORECASE,
)
_BBCODE_BAD_CLOSE_RE = re.compile(r"\[/[a-z]+=", re.IGNORECASE)
_BBCODE_PARAM_SPOILER_RE = re.compile(r"\[spoiler=", re.IGNORECASE)
_HTML_ENTITY_RE = re.compile(r"&(?:amp|lt|gt|quot);")
_MAX_IMAGE_BYTES = 2 * 1024 * 1024
_JPEG_SOF_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})
_JPEG_STANDALONE = frozenset({0x01, 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9})


def _image_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24 and data[12:16] == b"IHDR":
        w, h = struct.unpack_from(">II", data, 16)
        return w, h
    if data.startswith(b"\xff\xd8"):
        pos = 2
        n = len(data)
        while pos < n:
            if data[pos] != 0xFF:
                break
            while pos < n and data[pos] == 0xFF:
                pos += 1
            if pos >= n:
                break
            marker = data[pos]
            pos += 1
            if marker == 0xDA:
                break
            if marker in _JPEG_STANDALONE:
                continue
            if pos + 2 > n:
                break
            seg_len = struct.unpack_from(">H", data, pos)[0]
            if seg_len < 2 or pos + seg_len > n:
                break
            if marker in _JPEG_SOF_MARKERS and pos + 7 <= n:
                h, w = struct.unpack_from(">HH", data, pos + 3)
                return w, h
            pos += seg_len
    raise AssertionError(f"Unsupported or corrupt image format: {path}")


def test_nexusmods_metadata_limits_and_references() -> None:
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert 10 <= len(meta["mod_name"]) <= 120
    assert 40 <= len(meta["short_description"]) <= 350
    assert meta["game"] == "Crimson Desert"
    assert meta["language"] == "Indonesian"
    assert meta["version"] == __version__
    assert any(req["nexus_mod_id"] == 207 for req in meta["requirements"])

    expected_archives = {
        f"CrimsonDesert-BahasaIndonesia-StoryAndHints-v{__version__}-build27471360.zip",
        f"CrimsonDesert-BahasaIndonesia-StoryOnly-v{__version__}-build27471360.zip",
        f"CrimsonDesert-BahasaIndonesia-ManualRuntime-v{__version__}-build27471360.zip",
    }
    slots = [f["slot"] for f in meta["files"]]
    assert slots.count("main") == 1
    assert {f["archive"] for f in meta["files"]} == expected_archives
    for item in meta["files"]:
        assert item["version"] == meta["version"]


def test_nexusmods_bbcode_tags_balanced_and_clean() -> None:
    text = BBCODE_PATH.read_text(encoding="utf-8")
    assert "73.536" in text
    assert "73,536" in text
    assert "https://www.nexusmods.com/crimsondesert/mods/207" in text
    assert "https://github.com/aldiz1711/crimson-desert-id-mod" in text
    assert not _HTML_ENTITY_RE.findall(text), "Raw HTML entities found in NexusMods BBCode"
    assert not _BBCODE_BAD_CLOSE_RE.findall(text), "Closing BBCode tag must not carry parameters"
    assert not _BBCODE_PARAM_SPOILER_RE.findall(text), "Use plain [spoiler] on NexusMods"

    stack: list[str] = []
    for match in _BBCODE_TAG_RE.finditer(text):
        if match.group("close"):
            t = match.group("cname").lower()
            assert stack and stack[-1] == t, f"Mismatched closing [/{t}] (stack={stack})"
            stack.pop()
        else:
            stack.append(match.group("oname").lower())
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
        if entry["role"] == "header":
            assert w == 1300 and h == 372, f"Header banner {w}x{h} != 1300x372"
        else:
            assert w >= 1280 and h >= 720, f"{entry['path']} dimensions {w}x{h} below 1280x720"
            if entry["role"] == "cover":
                ratio = w / h
                assert abs(ratio - (16 / 9)) < 0.02, f"Cover banner aspect ratio {ratio:.3f} is not 16:9"
