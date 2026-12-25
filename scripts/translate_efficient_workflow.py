"""KV-cache-efficient, zero-tool single-turn run_workflow translator for Crimson Desert."""

import json
import subprocess
from pathlib import Path

REPO = Path(args.get("repo_dir", Path.cwd()))
BATCH_DIR = Path(args.get("batch_dir", str(REPO / "work" / "batches_hints")))
STYLE_PATH = Path(args.get("style_guide", str(REPO / "config" / "style_guide_hints.md")))
GLOSSARY_PATH = Path(args.get("glossary", str(REPO / "config" / "glossary.toml")))

STYLE_GUIDE = STYLE_PATH.read_text(encoding="utf-8")
GLOSSARY = GLOSSARY_PATH.read_text(encoding="utf-8")

table_prefix = args.get("table_prefix", "")
explicit_ids = list(args.get("batch_ids", []))
concurrency = int(args.get("concurrency", 8))
turns_per_worker = int(args.get("turns_per_worker", 3))
model_tier = args.get("model", "inherit")

if explicit_ids:
    batch_ids = explicit_ids
elif table_prefix:
    batch_ids = sorted(
        p.name.removesuffix(".in.json")
        for p in BATCH_DIR.glob(f"{table_prefix}_*.in.json")
    )
else:
    batch_ids = sorted(
        p.name.removesuffix(".in.json")
        for p in BATCH_DIR.glob("*.in.json")
    )

# Single-turn structured output schema: compact index-to-text pairs, zero file I/O tool calls
BATCH_SCHEMA = {
    "type": "object",
    "properties": {
        "translations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "i": {"type": "integer"},
                    "id": {"type": "string"},
                },
                "required": ["i", "id"],
            },
        }
    },
    "required": ["translations"],
}

STANDING_PROMPT = f"""You are a senior English-to-Indonesian game localization translator for Crimson Desert (dark fantasy RPG).

CRITICAL EXECUTION RULE:
- Do NOT call any file, shell, or search tools. All input lines are provided directly in each user message.
- Immediately translate every numbered line and return the result via `finish` in ONE single turn.
- Keep EVERY technical token EXACTLY verbatim (same spelling, case, count): `<br/>`, `{{Key:...}}`, `{{key:...}}`, `{{StaticInfo:...}}`, `{{Staticinfo:...}}`, `{{staticInfo:...}}`, `{{Interaction:...}}`, `{{Money:...}}`, `{{Param1}}`, `{{|Param1|}}`, `{{Param2}}`, `{{RepeatTick}}`, `{{emoji:...}}`, `{{EmojiTextureID ...}}`, `%0`, `%0#`, `%1`, `%2`, `%3`, `%4`, `%%`.
- Never leave English sentences untranslated. Keep glossary proper nouns (Pywel, Pailune, Greymanes, Black Bears, Abyss, Kliff, etc.) and specific skill/move names in English where appropriate per the guide below.

=== STYLE GUIDE ===
{STYLE_GUIDE}

=== GLOSSARY ===
{GLOSSARY}
"""


def _validate_out(in_path: Path, out_path: Path) -> tuple[bool, str]:
    if not out_path.is_file():
        return False, "missing"
    proc = subprocess.run(
        [
            "uv",
            "run",
            "cd-id-mod",
            "validate-batch",
            "--in-file",
            str(in_path),
            "--out-file",
            str(out_path),
            "--glossary",
            str(GLOSSARY_PATH),
            "--max-errors",
            "100",
        ],
        cwd=str(REPO),
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()


def _write_out_json(batch_id: str, table_name: str, trans_map: dict[str, str], out_path: Path) -> None:
    tmp = out_path.with_name(out_path.name + ".tmp")
    tmp.write_text(
        json.dumps(
            {"batch_id": batch_id, "table_name": table_name, "translations": trans_map},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    tmp.replace(out_path)


def _format_compact_prompt(batch_id: str, table_name: str, items: list[dict]) -> str:
    lines = [
        f"Translate ALL {len(items)} lines of `{table_name}` (batch `{batch_id}`) into natural Bahasa Indonesia.",
        f"Return `{{\"translations\": [{{\"i\": 0, \"id\": \"...\"}}, ...]}}` via `finish` with EVERY index 0..{len(items) - 1}. No tool calls.",
        "",
    ]
    for idx, it in enumerate(items):
        # Single-line tab-separated encoding; literal newlines escaped if any
        en = str(it["en"]).replace("\n", "\\n")
        lines.append(f"{idx}\t{en}")
    return "\n".join(lines)


async def run_worker_group(group_idx: int, group_batch_ids: list[str]) -> list[dict]:
    """Run up to `turns_per_worker` batches sequentially on ONE persistent agent handle to maximize KV cache reuse."""
    worker = agent(
        STANDING_PROMPT,
        schema=BATCH_SCHEMA,
        role=f"HintWorker-{group_idx + 1} ({group_batch_ids[0]}..{group_batch_ids[-1]})",
        model=model_tier,
    )
    results = []
    try:
        for batch_id in group_batch_ids:
            in_path = BATCH_DIR / f"{batch_id}.in.json"
            out_path = BATCH_DIR / f"{batch_id}.out.json"
            ok_prev, _ = _validate_out(in_path, out_path)
            if ok_prev:
                n = len(json.loads(in_path.read_text(encoding="utf-8"))["items"])
                results.append({"batch_id": batch_id, "ok": True, "items": n, "notes": "skipped-valid"})
                continue

            in_data = json.loads(in_path.read_text(encoding="utf-8"))
            table_name = str(in_data["table_name"])
            items = in_data["items"]

            try:
                resp = await worker(_format_compact_prompt(batch_id, table_name, items), BATCH_SCHEMA)
                idx_to_id: dict[int, str] = {}
                for rec in resp.get("translations", []):
                    idx_to_id[int(rec["i"])] = str(rec["id"]).replace("\\n", "\n")

                trans_map: dict[str, str] = {}
                missing_indices: list[int] = []
                for idx, it in enumerate(items):
                    if idx in idx_to_id:
                        trans_map[str(it["key"])] = idx_to_id[idx]
                    else:
                        missing_indices.append(idx)

                _write_out_json(batch_id, table_name, trans_map, out_path)
                ok_now, val_out = _validate_out(in_path, out_path)

                # Surgical single retry ONLY for failed/missing indices (tiny output, hot KV cache!)
                if not ok_now:
                    bad_keys = set()
                    for line in val_out.splitlines():
                        s = line.strip()
                        if s.startswith("MISSING:"):
                            bad_keys.add(s.split(":", 1)[1].strip())
                        elif s.startswith("ERROR ["):
                            # ERROR [rule] key: detail
                            rest = s.split("]", 1)[1].strip()
                            bad_keys.add(rest.split(":", 1)[0].strip())
                    fix_indices = sorted(
                        set(missing_indices)
                        | {idx for idx, it in enumerate(items) if str(it["key"]) in bad_keys}
                    )
                    if fix_indices and len(fix_indices) <= 60:
                        fix_lines = [
                            f"Validation errors for `{batch_id}`:\n{val_out}\n",
                            f"Fix ONLY these {len(fix_indices)} index/indices and return them in `translations` via `finish` (no tool calls):",
                        ]
                        for idx in fix_indices:
                            en_escaped = str(items[idx]["en"]).replace("\n", "\\n")
                            fix_lines.append(f"{idx}\t{en_escaped}")
                        fix_resp = await worker("\n".join(fix_lines), BATCH_SCHEMA)
                        for rec in fix_resp.get("translations", []):
                            ridx = int(rec["i"])
                            if 0 <= ridx < len(items):
                                trans_map[str(items[ridx]["key"])] = str(rec["id"]).replace("\\n", "\n")
                        _write_out_json(batch_id, table_name, trans_map, out_path)
                        ok_now, val_out = _validate_out(in_path, out_path)

                log(f"[{'done' if ok_now else 'fail'}] {batch_id}: ok={ok_now} items={len(items)} ({val_out.splitlines()[0] if val_out else ''})")
                results.append(
                    {
                        "batch_id": batch_id,
                        "ok": ok_now,
                        "items": len(items),
                        "notes": val_out.splitlines()[0] if val_out else "",
                    }
                )
            except BudgetExceeded:
                raise
            except Exception as exc:
                msg = str(exc)
                log(f"[fail] {batch_id}: {msg}")
                results.append({"batch_id": batch_id, "ok": False, "items": 0, "notes": f"error: {msg}"})
                if "HTTP 429" in msg or "RESOURCE_EXHAUSTED" in msg:
                    break
    finally:
        del worker
    return results


pending_ids = [bid for bid in batch_ids if not _validate_out(BATCH_DIR / f"{bid}.in.json", BATCH_DIR / f"{bid}.out.json")[0]]
skipped_count = len(batch_ids) - len(pending_ids)
log(
    f"Efficient runner target={table_prefix or 'custom'}: total={len(batch_ids)}, "
    f"already_valid={skipped_count}, pending={len(pending_ids)}, "
    f"concurrency={concurrency}, turns_per_worker={turns_per_worker}"
)

# Partition pending batches into worker groups of `turns_per_worker`
worker_groups = [
    pending_ids[i : i + turns_per_worker]
    for i in range(0, len(pending_ids), turns_per_worker)
]

all_results = []
quota_hit = False
for wave_start in range(0, len(worker_groups), concurrency):
    if quota_hit:
        log("Stopping remaining waves: HTTP 429 quota exhausted")
        break
    wave_groups = worker_groups[wave_start : wave_start + concurrency]
    phase(
        f"Wave {wave_start // concurrency + 1}: {len(wave_groups)} workers "
        f"({sum(len(g) for g in wave_groups)} batches)"
    )
    nested = await parallel(
        list(enumerate(wave_groups, start=wave_start)),
        lambda pair: run_worker_group(pair[0], pair[1]),
    )
    for grp_res in nested:
        all_results.extend(grp_res)
    if any(
        (not r.get("ok"))
        and ("HTTP 429" in str(r.get("notes", "")) or "RESOURCE_EXHAUSTED" in str(r.get("notes", "")))
        for r in all_results
    ):
        quota_hit = True

ok_total = skipped_count + sum(1 for r in all_results if r.get("ok"))
failed_ids = [r["batch_id"] for r in all_results if not r.get("ok")]
tok = tokens_used()
log(f"SUMMARY: {ok_total}/{len(batch_ids)} valid | failed={failed_ids} | tokens={tok}")
print(json.dumps({"ok": ok_total, "total": len(batch_ids), "failed": failed_ids, "tokens": tok}, ensure_ascii=False))
