"""Dynamic run_workflow script to translate Crimson Desert scene batches in parallel."""

import json
from pathlib import Path

REPO = Path("/home/watevr/Work/crimson-desert-id-mod")
BATCH_DIR = REPO / "work" / "batches"
STYLE_GUIDE = (REPO / "config" / "style_guide.md").read_text(encoding="utf-8")
GLOSSARY = (REPO / "config" / "glossary.toml").read_text(encoding="utf-8")

batch_ids = list(args.get("batch_ids", []))
model_tier = args.get("model", "inherit")
poteto_worker = "/home/watevr/.local/share/reins/vendor/plugins/codex/pstack/skills/poteto-mode/worker.md"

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

phase(f"Translate {len(batch_ids)} batch(es)")


async def translate_one(batch_id: str) -> dict:
    in_path = BATCH_DIR / f"{batch_id}.in.json"
    out_path = BATCH_DIR / f"{batch_id}.out.json"

    # Skip if already present and valid (idempotent wave resume)
    if out_path.is_file():
        try:
            in_data = json.loads(in_path.read_text(encoding="utf-8"))
            out_data = json.loads(out_path.read_text(encoding="utf-8"))
            exp_keys = {str(it["key"]) for it in in_data["items"]}
            got_keys = set(out_data.get("translations", {}).keys())
            if exp_keys == got_keys:
                log(f"[skip] {batch_id} already complete ({len(got_keys)} keys)")
                return {
                    "batch_id": batch_id,
                    "ok": True,
                    "out_path": str(out_path),
                    "item_count": len(got_keys),
                    "notes": "skipped-existing",
                }
        except Exception:
            pass

    prompt = f"""Translate batch {batch_id} for Crimson Desert Bahasa Indonesia story mod.

GOAL: Produce natural, dark-fantasy Bahasa Indonesia dialogue/story translations for every key in {in_path}, keeping all UI/technical tokens intact and zero English leaks.

RULES:
1. Read {in_path} completely using read_file (it contains chronological scene items with scene, speaker, key, en).
2. Translate EVERY single item into natural, idiomatic, character-consistent Bahasa Indonesia following the style guide and glossary below.
   - Read each scene's sequence together so pronouns (aku/kau vs saya/Anda vs hamba/Paduka) and tone stay consistent across speakers.
   - Preserve EVERY `<br/>`, `{{StaticInfo:...}}`, `{{Staticinfo:...}}`, `{{staticinfo:...}}`, `{{Money:...}}` token EXACTLY (same spelling, case, count).
   - Keep all proper nouns from glossary in English verbatim.
   - Do NOT leave any English sentences untranslated (unless the entire line is only a proper noun/interjection).
3. Write the result to {out_path} using write_file (Overwrite=true) as valid UTF-8 JSON with exact schema:
   {{
     "batch_id": "{batch_id}",
     "table_name": "<same table_name from input>",
     "translations": {{
       "<key>": "<Indonesian translation>"
     }}
   }}
4. Validate your output by running:
   cd {REPO} && uv run cd-id-mod validate-batch --in-file {in_path} --out-file {out_path}
5. If validation reports ANY missing key, extra key, or ERROR (or obvious proper_noun_dropped / repeated_word warning), fix {out_path} and re-run validate-batch until ok=True with 0 errors.
6. Call finish with batch_id, ok, out_path, item_count, and brief notes.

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
        log(f"[done] {batch_id}: ok={res.get('ok')} items={res.get('item_count')} ({res.get('notes')})")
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


results = await parallel(batch_ids, translate_one)
ok_count = sum(1 for r in results if r.get("ok"))
log(f"Wave summary: {ok_count}/{len(results)} succeeded | tokens={tokens_used()}")
print(json.dumps({"ok": ok_count, "total": len(results), "results": results}, ensure_ascii=False))
