"""CLI entry point for the Crimson Desert Bahasa Indonesia story mod toolchain."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cd_id_mod.codec import (
    parse_pamt,
    read_game_build_id,
    read_paloc_entry,
    serialize_paloc_container,
)
from cd_id_mod.runtime_installer import (
    detect_supported_build,
    install_runtime_bundle,
    stage_runtime_bundle,
    uninstall_runtime_bundle,
)

DEFAULT_GAME_DIR = Path.home() / ".local/share/Steam/steamapps/common/Crimson Desert"
DEFAULT_VENDOR_DIR = Path(__file__).resolve().parents[2] / "vendor" / "runtime"


def cmd_inspect(args: argparse.Namespace) -> int:
    game_dir = Path(args.game_dir)
    build = read_game_build_id(game_dir)
    supported = detect_supported_build(build) or "UNSUPPORTED"
    print(
        f"Build: {supported} | exe_size={build.exe_size} "
        f"pe_timestamp=0x{build.pe_timestamp:08X} size_of_image=0x{build.size_of_image:X}"
    )
    entries = parse_pamt(game_dir / "0020" / "0.pamt", full_paths=True)
    total = 0
    for entry in sorted(entries, key=lambda e: e.basename):
        container = read_paloc_entry(entry)
        tags = sorted({r.tag for r in container.entries})
        total += len(container.entries)
        print(f"  {entry.basename:30s} | tag={str(tags):6s} | rows={len(container.entries):6d} | {entry.path}")
    print(f"Total: {len(entries)} tables, {total} rows")
    return 0


def cmd_smoke_stage(args: argparse.Namespace) -> int:
    game_dir = Path(args.game_dir)
    out_dir = Path(args.out_dir)
    entries = {e.basename: e for e in parse_pamt(game_dir / "0020" / "0.pamt", full_paths=True)}
    target = entries["sequencer.paloc"]
    container = read_paloc_entry(target)
    edited = 0
    for rec in container.entries:
        if rec.key == "meetalustain_0030_dlc_player_00104":
            rec.value = "Dan soal para Greymanes... jangan coret kami dulu."
            edited += 1
        elif rec.key == "darkmoon_mount_4000_npc_00_00010":
            rec.value = "Mereka pergi menjalankan suatu misi, tetapi aku belum mendengar kabar darinya sejak saat itu."
            edited += 1
    if edited == 0:
        raise RuntimeError("Smoke keys not found in sequencer.paloc")
    new_bytes = serialize_paloc_container(container)
    staged = stage_runtime_bundle(game_dir, {target.path: new_bytes}, out_dir)
    for item in staged:
        print(f"Staged {item.game_path} ({item.size} bytes, sha256={item.sha256[:12]}...)")
    return 0


def cmd_install_runtime(args: argparse.Namespace) -> int:
    actions = install_runtime_bundle(
        Path(args.game_dir),
        Path(args.stage_dir),
        Path(args.vendor_dir),
    )
    for k, v in actions.items():
        print(f"{k}: {v}")
    print('Steam Launch Options required on Linux/Proton: WINEDLLOVERRIDES="winmm=n,b" %command%')
    return 0


def cmd_uninstall_runtime(args: argparse.Namespace) -> int:
    actions = uninstall_runtime_bundle(Path(args.game_dir), remove_loader=args.remove_loader)
    for k, v in actions.items():
        print(f"{k}: {v}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cd-id-mod")
    sub = p.add_subparsers(dest="command", required=True)

    p_ins = sub.add_parser("inspect", help="Inspect installed Crimson Desert 0020 PALOC tables")
    p_ins.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_ins.set_defaults(func=cmd_inspect)

    p_smk = sub.add_parser("smoke-stage", help="Build minimal PR-0 smoke runtime bundle")
    p_smk.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_smk.add_argument("--out-dir", default="dist/smoke-pr0")
    p_smk.set_defaults(func=cmd_smoke_stage)

    p_inst = sub.add_parser("install-runtime", help="Install staged bundle via CdummRuntime.asi")
    p_inst.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_inst.add_argument("--stage-dir", required=True)
    p_inst.add_argument("--vendor-dir", default=str(DEFAULT_VENDOR_DIR))
    p_inst.set_defaults(func=cmd_install_runtime)

    p_uninst = sub.add_parser("uninstall-runtime", help="Remove runtime manifest and staged files")
    p_uninst.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_uninst.add_argument("--remove-loader", action="store_true")
    p_uninst.set_defaults(func=cmd_uninstall_runtime)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
