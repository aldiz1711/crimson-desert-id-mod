"""Dynamic run_workflow script to translate Crimson Desert scene batches in concurrent waves."""

import json
import subprocess
from pathlib import Path

REPO = Path("/home/watevr/Work/crimson-desert-id-mod")
BATCH_DIR = REPO / "work" / "batches"
STYLE_GUIDE = (REPO / "config" / "style_guide.md").read_text(encoding="utf-8")
GLOSSARY = (REPO / "config" / "glossary.toml").read_text(encoding="utf-8")

table_prefix = args.get("table_prefix", "")
explicit_ids = list(args.get("batch_ids", []))
concurrency = int(args.get("concurrency", 16))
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

RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "batch_id": {"type": "string"},
        "ok": {"type": "boolean"},
        "out_path": {"type": "string"},
        "item_count": {"type": "integer"},
        "notes": {"type": "string"},
    },
    "required": ["batch_id", "ok", "out_path", "item_count", "notes"],
}


def _is_already_valid(batch_id: str) -> bool:
    in_path = BATCH_DIR / f"{batch_id}.in.json"
    out_path = BATCH_DIR / f"{batch_id}.out.json"
    if not out_path.is_file():
        return False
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
        ],
        cwd=str(REPO),
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


async def translate_one(batch_id: str) -> dict:
    in_path = BATCH_DIR / f"{batch_id}.in.json"
    out_path = BATCH_DIR / f"{batch_id}.out.json"

    if _is_already_valid(batch_id):
        n = len(json.loads(in_path.read_text(encoding="utf-8"))["items"])
        log(f"[skip] {batch_id} already valid ({n} items)")
        return {
            "batch_id": batch_id,
            "ok": True,
            "out_path": str(out_path),
            "item_count": n,
            "notes": "skipped-valid",
        }

    prompt = f"""Translate batch {batch_id} for the Crimson Desert Bahasa Indonesia story mod.

GOAL: Translate every item in {in_path} into natural, idiomatic, dark-fantasy Bahasa Indonesia while preserving all technical tokens verbatim and passing strict validation with 0 errors.

STEPS:
1. Read {in_path} completely with read_file. Notice each item has scene, speaker, key, and en (and optional context_before).
2. Translate EVERY key into natural, expressive Bahasa Indonesia following the style guide and glossary below:
   - Read each scene's chronological flow so pronouns (aku/kau vs saya/Anda vs hamba/Paduka) stay consistent for each speaker.
   - Keep EVERY `<br/>`, `{{StaticInfo:...}}`, `{{Staticinfo:...}}`, `{{staticinfo:...}}`, `{{Money:...}}` token EXACTLY verbatim (same spelling, case, count).
   - Keep glossary proper nouns (Pywel, Pailune, Greymanes, Black Bears, Abyss, Kliff, etc.) verbatim in English.
   - Never leave English sentences untranslated.
3. Write valid UTF-8 JSON to {out_path} with write_file (Overwrite=true):
   {{
     "batch_id": "{batch_id}",
     "table_name": "<same table_name from input>",
     "translations": {{
       "<key>": "<Indonesian translation>"
     }}
   }}
4. Validate by running:
   cd {REPO} && uv run cd-id-mod validate-batch --in-file {in_path} --out-file {out_path}
5. Fix ANY missing key, extra key, or ERROR (and fix obvious proper_noun_dropped or repeated_word warnings) until validate-batch exits 0 with errors=0.
6. Call finish with batch_id, ok=true, out_path, item_count, and a short summary.

=== STYLE GUIDE ===
{STYLE_GUIDE}

=== GLOSSARY ===
{GLOSSARY}
"""
    try:
        res = await agent(
            prompt,
            schema=RESULT_SCHEMA,
            role=f"Translate {batch_id}",
            model=model_tier,
        )
        valid_now = _is_already_valid(batch_id)
        res["ok"] = bool(res.get("ok")) and valid_now
        if not valid_now:
            res["notes"] = f"post-check failed: {res.get('notes', '')}"
        log(f"[done] {batch_id}: ok={res['ok']} items={res.get('item_count')}")
        return res
    except BudgetExceeded:
        raise
    except Exception as exc:
        log(f"[fail] {batch_id}: {exc}")
        return {
            "batch_id": batch_id,
            "ok": False,
            "out_path": str(out_path),
            "item_count": 0,
            "notes": f"error: {exc}",
        }


pending_ids = [bid for bid in batch_ids if not _is_already_valid(bid)]
skipped_count = len(batch_ids) - len(pending_ids)
log(f"Target={table_prefix or 'custom'}: total={len(batch_ids)}, already_valid={skipped_count}, pending={len(pending_ids)}, concurrency={concurrency}")

all_results = []
quota_hit = False
for wave_idx in range(0, len(pending_ids), concurrency):
    if quota_hit:
        log(f"Stopping before wave {wave_idx // concurrency + 1}: quota exhausted")
        break
    chunk = pending_ids[wave_idx : wave_idx + concurrency]
    phase(f"Wave {wave_idx // concurrency + 1}: {chunk[0]}..{chunk[-1]} ({len(chunk)} batches)")
    wave_res = await parallel(chunk, translate_one)
    all_results.extend(wave_res)
    wave_ok = sum(1 for r in wave_res if r.get("ok"))
    log(f"Wave {wave_idx // concurrency + 1} done: {wave_ok}/{len(wave_res)} ok")
    if any(
        (not r.get("ok"))
        and ("HTTP 429" in str(r.get("notes", "")) or "RESOURCE_EXHAUSTED" in str(r.get("notes", "")))
        for r in wave_res
    ):
        quota_hit = True

ok_total = skipped_count + sum(1 for r in all_results if r.get("ok"))
failed_ids = [r["batch_id"] for r in all_results if not r.get("ok")]
log(f"ALL DONE: {ok_total}/{len(batch_ids)} valid | failed={failed_ids} | tokens={tokens_used()}")
print(json.dumps({"ok": ok_total, "total": len(batch_ids), "failed": failed_ids}, ensure_ascii=False))
