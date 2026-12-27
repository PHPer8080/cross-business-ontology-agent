import re

import pytest
import yaml

from knowledge_catalog.deploy import DEFINITIONS_DIR, definition_for


@pytest.mark.parametrize("target", ["moving", "ec"])
def test_context_set(target):
    dataset, columns, glossary = definition_for(target)
    bundle = DEFINITIONS_DIR / target / "context_set" / "bundle"
    entries = {
        "agents": ("Context Set", None),
        "documents": ("Knowledge Base Index", "agents"),
        "documents/business-rules": ("Knowledge Base", "documents"),
    }
    files = {f"{key}.md" for key in entries} | {"index.md", "_links.yaml"}
    paths = list(bundle.rglob("*"))
    assert not any(path.is_symlink() for path in paths)
    assert {path.relative_to(bundle).as_posix() for path in paths if path.is_file()} == files
    pages = {}
    for name in files - {"_links.yaml"}:
        start, header, body = (bundle / name).read_text().split("---\n", 2)
        assert not start
        metadata = yaml.safe_load(header)
        if name == "index.md":
            assert metadata == {"okf_version": "0.3"} and not body.strip()
            continue
        key = name.removesuffix(".md")
        kind, parent = entries[key]
        assert metadata["type"] == kind
        assert metadata.get("extra", {}).get("resource", {}).get("parent") == parent
        assert body.startswith(f"# {metadata['title']}\n")
        assert not re.search(r"\[\[|\]\(|projects/|\bSELECT\b", body, re.I)
        if key == "agents":
            assert metadata["title"] == glossary["displayName"]
            assert 50 <= len(metadata["description"]) <= 1024
        pages[key] = body

    links = yaml.safe_load((bundle / "_links.yaml").read_text())["links"]
    assert len(links) == len(entries) - 1
    for key, (_, parent) in entries.items():
        if parent:
            assert f"`{key}`" in pages[parent]
            assert {"type": "related", "entries": [parent, key]} in links

    rules = pages["documents/business-rules"]
    allowed = set(columns).union(*columns.values())
    allowed.update(f"{table}.{field}" for table, fields in columns.items() for field in fields)
    for ext in ("sql", "json"):
        assert f"`{dataset}.{ext}`" in rules
        allowed.add(f"{dataset}.{ext}")
    for identifier in re.findall(r"`([a-z][a-z_]+[._][a-z_.]+)`", rules):
        assert identifier in allowed
