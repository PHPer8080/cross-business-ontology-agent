import ast
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


@pytest.mark.parametrize("retired", ["ec_analytics_agent", "cross_business_ontology_agent/skills"])
def test_retired_paths_absent(retired):
    # Git の差分に出ない空ディレクトリやリンク切れも移行漏れとして検出する。
    path = SRC / retired
    try:
        path.lstat()
    except FileNotFoundError:
        return
    pytest.fail(f"移行後に不要なパスが残っています: {path.relative_to(ROOT)}")


def test_no_bundled_skill_files():
    # 名前変更時に旧パッケージと新パッケージのどちらへ混入しても検出する。
    bundled = [
        path.relative_to(ROOT)
        for path in SRC.rglob("*")
        if (path.is_file() or path.is_symlink())
        and (path.name.lower() == "skill.md" or {"skills", "references"}.intersection(path.relative_to(SRC).parts))
    ]
    assert not bundled


def test_no_local_skill_loader():
    for path in SRC.rglob("*.py"):
        if path.name.startswith(".env"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert all(alias.name != "load_skill_from_dir" for alias in node.names), path
            if isinstance(node, ast.Attribute):
                assert node.attr != "load_skill_from_dir", path
            if isinstance(node, ast.keyword):
                assert node.arg != "skills_folder", path


def test_build_excludes_local_skills():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    excluded = project["tool"]["hatch"]["build"]["exclude"]
    assert {"/src/**/skills", "/src/**/SKILL.md", "/src/**/references"}.issubset(excluded)
