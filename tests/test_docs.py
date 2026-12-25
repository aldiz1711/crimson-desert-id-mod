"""Automated checks keeping Markdown docs, links, CLI references, and row counts accurate."""

from __future__ import annotations

import gzip
import re
from pathlib import Path

from cd_id_mod.cli import build_parser

REPO_ROOT = Path(__file__).resolve().parents[1]
DOC_FILES = [
    REPO_ROOT / "README.md",
    REPO_ROOT / "README.id.md",
    REPO_ROOT / "CHANGELOG.md",
    REPO_ROOT / "CONTRIBUTING.md",
    REPO_ROOT / "CODE_OF_CONDUCT.md",
    REPO_ROOT / "SECURITY.md",
    REPO_ROOT / "docs" / "INSTALL.md",
    REPO_ROOT / "docs" / "ARCHITECTURE.md",
    REPO_ROOT / "docs" / "TRANSLATION_GUIDE.md",
    REPO_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md",
]
_MD_LINK_RE = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\]\([^)]*\))*\]\(([^)]+)\)")
_CLI_CMD_RE = re.compile(r"cd-id-mod\s+([a-z][a-z0-9-]*)")
_ISSUE_TEMPLATE_REF_RE = re.compile(r"issues/new\?template=([A-Za-z0-9._-]+\.ya?ml)")


def _registered_cli_subcommands() -> set[str]:
    parser = build_parser()
    for action in parser._actions:
        if hasattr(action, "choices") and isinstance(action.choices, dict):
            return set(action.choices.keys())
    raise AssertionError("CLI parser has no subcommands")


def test_all_doc_relative_links_and_issue_templates_resolve() -> None:
    missing: list[str] = []
    for doc_path in DOC_FILES:
        assert doc_path.is_file(), f"Expected documentation file missing: {doc_path}"
        text = doc_path.read_text(encoding="utf-8")
        for target in _MD_LINK_RE.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            rel = target.split("#", 1)[0].strip()
            if not rel:
                continue
            resolved = (doc_path.parent / rel).resolve()
            if not resolved.exists():
                missing.append(f"{doc_path.relative_to(REPO_ROOT)} -> {target}")
        for tpl in _ISSUE_TEMPLATE_REF_RE.findall(text):
            if not (REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / tpl).is_file():
                missing.append(f"{doc_path.relative_to(REPO_ROOT)} -> issue template {tpl}")
    assert not missing, f"Broken relative doc links or templates: {missing}"


def test_all_documented_cli_subcommands_exist() -> None:
    valid_cmds = _registered_cli_subcommands()
    unknown: list[str] = []
    for doc_path in DOC_FILES:
        text = doc_path.read_text(encoding="utf-8")
        for cmd in _CLI_CMD_RE.findall(text):
            if cmd not in valid_cmds:
                unknown.append(f"{doc_path.relative_to(REPO_ROOT)}: cd-id-mod {cmd}")
    assert not unknown, f"Unknown CLI commands in docs: {unknown}"


def test_readme_row_counts_match_snapshots() -> None:
    with gzip.open(REPO_ROOT / "translations" / "full_story_hints_id.jsonl.gz", "rt", encoding="utf-8") as fh:
        full_count = sum(1 for ln in fh if ln.strip())
    with gzip.open(REPO_ROOT / "translations" / "tier1_id.jsonl.gz", "rt", encoding="utf-8") as fh:
        tier1_count = sum(1 for ln in fh if ln.strip())

    readme_en = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    readme_id = (REPO_ROOT / "README.id.md").read_text(encoding="utf-8")
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    arch = (REPO_ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")

    assert f"{full_count:,}" in readme_en
    assert f"{tier1_count:,}" in readme_en
    assert f"{full_count:,}" in changelog
    assert f"{tier1_count:,}" in changelog
    assert f"{full_count:,}" in arch
    assert f"{full_count:,}".replace(",", ".") in readme_id
    assert f"{tier1_count:,}".replace(",", ".") in readme_id
