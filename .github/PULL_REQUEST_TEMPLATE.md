## Why
<!-- State the problem this PR solves or the translation improvement it makes. -->

## What changed
<!-- List the concrete changes in this PR. -->

## Verification
- [ ] `uv run ruff check src/ tests/ scripts/` passes with 0 errors.
- [ ] `uv run pytest -v` passes (including `tests/test_snapshots.py` and `tests/test_docs.py`).
- [ ] No vanilla `.paz`, `.pamt`, `.paloc`, `.dll`, `.asi`, or `source_en` strings were committed.
- [ ] Translation edits follow `config/glossary.toml` and preserve all technical tokens.
