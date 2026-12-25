"""Binary codecs for Crimson Desert 2.07.03 PAMT, PAZ, PALOC, and PE build IDs."""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from pathlib import Path

import lz4.block
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms

HASH_INITVAL = 0x000C5EDE
IV_XOR = 0x60616263
XOR_DELTAS = (
    0x00000000,
    0x0A0A0A0A,
    0x0C0C0C0C,
    0x06060606,
    0x0E0E0E0E,
    0x0A0A0A0A,
    0x06060606,
    0x02020202,
)

PALOC_MAGIC = b"paloc"
CONTAINER_HEADER_SIZE = 512
_CONTAINER_SIZES = struct.Struct("<III")
_RECORD_HDR = struct.Struct("<III")
_U32 = struct.Struct("<I")
_MAX_KEY_LEN = 128
_MAX_PAZ_COUNT = 10_000


class CodecError(Exception):
    """Raised when archive or PALOC framing fails validation."""


@dataclass(frozen=True)
class PazEntry:
    path: str
    paz_file: Path
    offset: int
    comp_size: int
    orig_size: int
    flags: int
    paz_index: int

    @property
    def basename(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def compressed(self) -> bool:
        return self.comp_size != self.orig_size


@dataclass
class PalocEntry:
    tag: int
    reserved: int
    key: str
    value: str

    def encode(self) -> bytes:
        k = self.key.encode("utf-8")
        v = self.value.encode("utf-8")
        return _RECORD_HDR.pack(self.tag, self.reserved, len(k)) + k + _U32.pack(len(v)) + v


@dataclass
class PalocContainer:
    entries: list[PalocEntry]
    original_bytes: bytes
    original_payload: bytes


@dataclass(frozen=True)
class GameBuildId:
    exe_size: int
    pe_timestamp: int
    size_of_image: int
    paver_hex: str


def hashlittle(data: bytes, initval: int = 0) -> int:
    """Bob Jenkins lookup3 hashlittle."""
    length = len(data)
    a = b = c = (0xDEADBEEF + length + initval) & 0xFFFFFFFF
    offset = 0
    while length > 12:
        a = (a + struct.unpack_from("<I", data, offset)[0]) & 0xFFFFFFFF
        b = (b + struct.unpack_from("<I", data, offset + 4)[0]) & 0xFFFFFFFF
        c = (c + struct.unpack_from("<I", data, offset + 8)[0]) & 0xFFFFFFFF

        a = (a - c) & 0xFFFFFFFF
        a ^= ((c << 4) | (c >> 28)) & 0xFFFFFFFF
        c = (c + b) & 0xFFFFFFFF
        b = (b - a) & 0xFFFFFFFF
        b ^= ((a << 6) | (a >> 26)) & 0xFFFFFFFF
        a = (a + c) & 0xFFFFFFFF
        c = (c - b) & 0xFFFFFFFF
        c ^= ((b << 8) | (b >> 24)) & 0xFFFFFFFF
        b = (b + a) & 0xFFFFFFFF
        a = (a - c) & 0xFFFFFFFF
        a ^= ((c << 16) | (c >> 16)) & 0xFFFFFFFF
        c = (c + b) & 0xFFFFFFFF
        b = (b - a) & 0xFFFFFFFF
        b ^= ((a << 19) | (a >> 13)) & 0xFFFFFFFF
        a = (a + c) & 0xFFFFFFFF
        c = (c - b) & 0xFFFFFFFF
        c ^= ((b << 4) | (b >> 28)) & 0xFFFFFFFF
        b = (b + a) & 0xFFFFFFFF

        offset += 12
        length -= 12

    if length > 0:
        padded = data[offset:] + b"\x00" * (12 - length)
        if length >= 1:
            a = (a + padded[0]) & 0xFFFFFFFF
        if length >= 2:
            a = (a + (padded[1] << 8)) & 0xFFFFFFFF
        if length >= 3:
            a = (a + (padded[2] << 16)) & 0xFFFFFFFF
        if length >= 4:
            a = (a + (padded[3] << 24)) & 0xFFFFFFFF
        if length >= 5:
            b = (b + padded[4]) & 0xFFFFFFFF
        if length >= 6:
            b = (b + (padded[5] << 8)) & 0xFFFFFFFF
        if length >= 7:
            b = (b + (padded[6] << 16)) & 0xFFFFFFFF
        if length >= 8:
            b = (b + (padded[7] << 24)) & 0xFFFFFFFF
        if length >= 9:
            c = (c + padded[8]) & 0xFFFFFFFF
        if length >= 10:
            c = (c + (padded[9] << 8)) & 0xFFFFFFFF
        if length >= 11:
            c = (c + (padded[10] << 16)) & 0xFFFFFFFF
        if length >= 12:
            c = (c + (padded[11] << 24)) & 0xFFFFFFFF

        c ^= b
        c = (c - ((b << 14) | (b >> 18))) & 0xFFFFFFFF
        a ^= c
        a = (a - ((c << 11) | (c >> 21))) & 0xFFFFFFFF
        b ^= a
        b = (b - ((a << 25) | (a >> 7))) & 0xFFFFFFFF
        c ^= b
        c = (c - ((b << 16) | (b >> 16))) & 0xFFFFFFFF
        a ^= c
        a = (a - ((c << 4) | (c >> 28))) & 0xFFFFFFFF
        b ^= a
        b = (b - ((a << 14) | (a >> 18))) & 0xFFFFFFFF
        c ^= b
        c = (c - ((b << 24) | (b >> 8))) & 0xFFFFFFFF

    return c


def derive_key_iv(filename: str) -> tuple[bytes, bytes]:
    basename = os.path.basename(filename).lower()
    seed = hashlittle(basename.encode("utf-8"), HASH_INITVAL)
    iv = struct.pack("<I", seed) * 4
    key_base = seed ^ IV_XOR
    key = b"".join(struct.pack("<I", key_base ^ d) for d in XOR_DELTAS)
    return key, iv


def chacha20_crypt(data: bytes, filename: str) -> bytes:
    key, iv = derive_key_iv(filename)
    cipher = Cipher(algorithms.ChaCha20(key, iv), mode=None)
    return cipher.encryptor().update(data)


def _read_name_tree(data: bytes, start: int, end: int, compact: bool) -> dict[int, tuple[int, str]]:
    nodes: dict[int, tuple[int, str]] = {}
    pos = start
    while pos < end:
        rel = pos - start
        if compact:
            distance = 0
            for shift in range(0, 35, 7):
                if pos >= end:
                    raise CodecError("Truncated varint in PAMT name tree")
                val = data[pos]
                pos += 1
                distance |= (val & 0x7F) << shift
                if not (val & 0x80):
                    break
            else:
                raise CodecError("Oversized varint in PAMT name tree")
            parent = rel - distance if distance else 0xFFFFFFFF
            if distance and parent not in nodes:
                raise CodecError("Invalid parent offset in compact PAMT name tree")
        else:
            if pos + 4 > end:
                raise CodecError("Truncated parent in legacy PAMT name tree")
            parent = struct.unpack_from("<I", data, pos)[0]
            pos += 4
        if pos >= end or pos + 1 + data[pos] > end:
            raise CodecError("Truncated node name in PAMT name tree")
        nlen = data[pos]
        pos += 1
        name = data[pos : pos + nlen].decode("utf-8")
        pos += nlen
        nodes[rel] = (parent, name)
    return nodes


def _build_tree_path(tree: dict[int, tuple[int, str]], ref: int, compact: bool) -> str:
    parts: list[str] = []
    cur = ref
    while cur != 0xFFFFFFFF and len(parts) < 64:
        if cur not in tree:
            if compact:
                raise CodecError("Invalid node reference in compact PAMT")
            break
        parent, name = tree[cur]
        parts.append(name)
        cur = parent
    if compact and cur != 0xFFFFFFFF:
        raise CodecError("Cyclic or excessively deep PAMT name tree")
    return "".join(reversed(parts))


def parse_pamt(pamt_path: Path, paz_dir: Path | None = None, *, full_paths: bool = True) -> list[PazEntry]:
    data = pamt_path.read_bytes()
    if paz_dir is None:
        paz_dir = pamt_path.parent
    if len(data) < 32:
        raise CodecError(f"PAMT truncated: {len(data)} bytes")

    pamt_stem = int(pamt_path.stem)
    off = 4
    paz_count = struct.unpack_from("<I", data, off)[0]
    off += 4
    if paz_count > _MAX_PAZ_COUNT:
        raise CodecError(f"Implausible paz_count {paz_count}")
    off += 8

    for i in range(paz_count):
        off += 8
        if i < paz_count - 1:
            off += 4

    if off + 4 > len(data):
        raise CodecError("PAMT truncated before folder_size")
    folder_size = struct.unpack_from("<I", data, off)[0]
    off += 4
    folder_end = off + folder_size
    if folder_end > len(data):
        raise CodecError("PAMT folder section exceeds file size")
    compact = bool(folder_size and data[off] == 0)
    folders = _read_name_tree(data, off, folder_end, compact)
    root_prefix = ""
    for parent, name in folders.values():
        if parent == 0xFFFFFFFF:
            root_prefix = name
    off = folder_end

    if off + 4 > len(data):
        raise CodecError("PAMT truncated before node_size")
    node_size = struct.unpack_from("<I", data, off)[0]
    off += 4
    node_end = off + node_size
    if node_end > len(data):
        raise CodecError("PAMT node section exceeds file size")
    if not folder_size and node_size:
        compact = data[off] == 0
    nodes = _read_name_tree(data, off, node_end, compact)
    off = node_end

    if off + 4 > len(data):
        raise CodecError("PAMT truncated before folder_count")
    folder_count = struct.unpack_from("<I", data, off)[0]
    off += 4
    folder_records_start = off
    off += folder_count * 16
    if (
        not paz_count
        and not folder_size
        and not node_size
        and not folder_count
        and data[off:] == b"\x01\x00\x00\x00\x00"
    ):
        return []
    if off + 4 > len(data):
        raise CodecError("PAMT missing file_count")

    file_count = struct.unpack_from("<I", data, off)[0]
    off += 4
    records_end = off + file_count * 20
    if records_end > len(data):
        raise CodecError("PAMT file records exceed file size")

    file_folders: dict[int, str] = {}
    if full_paths:
        for pos in range(folder_records_start, folder_records_start + folder_count * 16, 16):
            _, folder_ref, first, count = struct.unpack_from("<IIII", data, pos)
            if first + count > file_count:
                raise CodecError("PAMT folder file range out of bounds")
            fpath = _build_tree_path(folders, folder_ref, compact).strip("/")
            for idx in range(first, first + count):
                file_folders[idx] = fpath

    extensions: list[str] = []
    if compact:
        if records_end + 4 > len(data):
            raise CodecError("PAMT missing extension table")
        ext_size = struct.unpack_from("<I", data, records_end)[0]
        ext_end = records_end + 4 + ext_size
        if ext_end != len(data):
            raise CodecError("PAMT extension table does not tile file")
        ext_data = data[records_end + 4 : ext_end]
        if not ext_data.endswith(b"\x00"):
            raise CodecError("PAMT extension table is not null-terminated")
        extensions = ext_data[:-1].decode("utf-8").split("\x00")

    entries: list[PazEntry] = []
    for idx in range(file_count):
        node_ref, paz_offset, comp_size, orig_size, flags = struct.unpack_from("<IIIII", data, off)
        off += 20
        paz_index = flags & 0xFFFF
        node_path = _build_tree_path(nodes, node_ref, compact)
        if compact:
            ext_id = flags >> 24
            if ext_id >= len(extensions):
                raise CodecError("PAMT extension id out of bounds")
            node_path += extensions[ext_id]
        prefix = file_folders.get(idx, "") if full_paths else root_prefix
        full = f"{prefix}/{node_path}" if prefix else node_path
        full = full.replace("\\", "/").lstrip("/").lower()
        entries.append(
            PazEntry(
                path=full,
                paz_file=paz_dir / f"{pamt_stem + paz_index}.paz",
                offset=paz_offset,
                comp_size=comp_size,
                orig_size=orig_size,
                flags=flags,
                paz_index=paz_index,
            )
        )
    return entries


def parse_paloc_stream(data: bytes) -> list[PalocEntry]:
    if len(data) < 4:
        raise CodecError("PALOC stream too short")
    out: list[PalocEntry] = []
    pos = 0
    end = len(data) - 4
    while pos < end:
        if pos + _RECORD_HDR.size > end:
            raise CodecError(f"Truncated PALOC record header at {pos}")
        tag, reserved, klen = _RECORD_HDR.unpack_from(data, pos)
        pos += _RECORD_HDR.size
        if klen > _MAX_KEY_LEN or pos + klen + 4 > end:
            raise CodecError(f"Implausible PALOC key_len {klen} at {pos}")
        raw_key = data[pos : pos + klen]
        pos += klen
        vlen = _U32.unpack_from(data, pos)[0]
        pos += 4
        if pos + vlen > end:
            raise CodecError(f"PALOC value_len {vlen} overruns table at {pos}")
        raw_val = data[pos : pos + vlen]
        pos += vlen
        try:
            out.append(PalocEntry(tag, reserved, raw_key.decode("utf-8"), raw_val.decode("utf-8")))
        except UnicodeDecodeError as exc:
            raise CodecError(f"PALOC record {len(out)} invalid UTF-8: {exc}") from exc

    if pos != end:
        raise CodecError(f"PALOC stream ended at {pos}, expected {end}")
    declared = _U32.unpack_from(data, end)[0]
    if declared != len(out):
        raise CodecError(f"PALOC trailer declares {declared} records, parsed {len(out)}")
    return out


def serialize_paloc_stream(entries: list[PalocEntry]) -> bytes:
    buf = bytearray()
    for entry in entries:
        buf += entry.encode()
    buf += _U32.pack(len(entries))
    return bytes(buf)


def is_paloc_container(data: bytes) -> bool:
    return data[: len(PALOC_MAGIC)] == PALOC_MAGIC


def parse_paloc_container(data: bytes) -> PalocContainer:
    if len(data) < CONTAINER_HEADER_SIZE:
        raise CodecError(f"PALOC container shorter than {CONTAINER_HEADER_SIZE} bytes")
    if not is_paloc_container(data):
        raise CodecError("Missing 'paloc' magic")
    sizes_at = len(PALOC_MAGIC)
    pad_at = sizes_at + _CONTAINER_SIZES.size
    zero, body_size, payload_size = _CONTAINER_SIZES.unpack_from(data, sizes_at)
    if zero != 0:
        raise CodecError(f"Unexpected non-zero header field {zero}")
    if any(data[pad_at:CONTAINER_HEADER_SIZE]):
        raise CodecError("PALOC header padding is not zero")
    body = data[CONTAINER_HEADER_SIZE:]
    if len(body) != body_size:
        raise CodecError(f"PALOC body_size mismatch: header={body_size}, actual={len(body)}")
    try:
        payload = lz4.block.decompress(body, uncompressed_size=payload_size)
    except Exception as exc:
        raise CodecError(f"PALOC LZ4 decompression failed: {exc}") from exc
    if len(payload) != payload_size:
        raise CodecError(f"PALOC LZ4 payload mismatch: expected={payload_size}, actual={len(payload)}")
    entries = parse_paloc_stream(payload)
    if serialize_paloc_stream(entries) != payload:
        raise CodecError("PALOC record stream failed byte-exact round-trip")
    return PalocContainer(entries=entries, original_bytes=bytes(data), original_payload=payload)


def serialize_paloc_container(container: PalocContainer) -> bytes:
    payload = serialize_paloc_stream(container.entries)
    if payload == container.original_payload:
        return container.original_bytes
    body = lz4.block.compress(payload, store_size=False)
    header = bytearray(CONTAINER_HEADER_SIZE)
    header[: len(PALOC_MAGIC)] = PALOC_MAGIC
    _CONTAINER_SIZES.pack_into(header, len(PALOC_MAGIC), 0, len(body), len(payload))
    return bytes(header) + body


def read_paloc_entry(entry: PazEntry) -> PalocContainer:
    with open(entry.paz_file, "rb") as f:
        f.seek(entry.offset)
        raw = f.read(entry.comp_size)
    if len(raw) != entry.comp_size:
        raise CodecError(f"Short read for {entry.path}: got {len(raw)} of {entry.comp_size}")
    if is_paloc_container(raw):
        plain = raw
    else:
        plain = chacha20_crypt(raw, entry.basename)
        if not is_paloc_container(plain):
            raise CodecError(f"{entry.path} did not decrypt to a valid 'paloc' container")
    return parse_paloc_container(plain)


def read_game_build_id(game_dir: Path) -> GameBuildId:
    exe_path = game_dir / "bin64" / "CrimsonDesert.exe"
    paver_path = game_dir / "meta" / "0.paver"
    if not exe_path.is_file():
        raise CodecError(f"Missing game executable: {exe_path}")
    if not paver_path.is_file():
        raise CodecError(f"Missing paver file: {paver_path}")
    with open(exe_path, "rb") as f:
        header = f.read(4096)
        f.seek(0, 2)
        exe_size = f.tell()
    if len(header) < 0x40 or header[:2] != b"MZ":
        raise CodecError("Invalid DOS header in CrimsonDesert.exe")
    pe_off = struct.unpack_from("<I", header, 0x3C)[0]
    if pe_off + 88 > len(header) or header[pe_off : pe_off + 4] != b"PE\x00\x00":
        raise CodecError("Invalid PE header in CrimsonDesert.exe")
    pe_timestamp = struct.unpack_from("<I", header, pe_off + 8)[0]
    size_of_image = struct.unpack_from("<I", header, pe_off + 24 + 56)[0]
    paver_hex = paver_path.read_bytes().hex()
    return GameBuildId(
        exe_size=exe_size,
        pe_timestamp=pe_timestamp,
        size_of_image=size_of_image,
        paver_hex=paver_hex,
    )
