# Contributing to crimson-desert-id-mod

Contributions are welcome for both Bahasa Indonesia translation quality and Python build toolchain improvements.

## Ways to contribute

1. **Report a typo or awkward translation:** open a [Translation Fix issue](https://github.com/aldiz1711/crimson-desert-id-mod/issues/new?template=translation_typo.yml) with the screenshot or exact quote and your suggested Indonesian wording.
2. **Submit translation edits:** follow [docs/TRANSLATION_GUIDE.md](docs/TRANSLATION_GUIDE.md), preserve every technical token, and follow [config/glossary.toml](config/glossary.toml) plus the style guides in `config/style_guide.md` and `config/style_guide_hints.md`.
3. **Improve the toolchain or patch support:** fork the repository, create a feature branch from `main`, and open a Pull Request.

## Local development setup

Requirements: Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run ruff check src/ tests/ scripts/
uv run pytest -v
```

Tests that inspect a live Crimson Desert installation skip automatically when the game directory is absent. Offline unit tests and full snapshot integrity checks run in under 1 second.

## Pull request rules

- Keep each PR focused on one change.
- Run `uv run ruff check src/ tests/ scripts/` and `uv run pytest -v` before opening a PR.
- Never commit vanilla game archives (`.paz`, `.pamt`, `.paloc`), third-party loaders (`winmm.dll`, `CdummRuntime.asi`), or vanilla English source text (`source_en`) to Git.
- Follow the [Code of Conduct](CODE_OF_CONDUCT.md) and the Pull Request checklist in `.github/PULL_REQUEST_TEMPLATE.md`.
