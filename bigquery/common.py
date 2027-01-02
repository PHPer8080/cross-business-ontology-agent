import json
import os
import re
import sys
from pathlib import Path
from typing import NamedTuple

PROJECT_ENV = {"ec": "EC_PROJECT_ID", "moving": "MOVING_PROJECT_ID"}
SCHEMAS_ROOT = Path(__file__).resolve().parent.parent / "terraform"
TYPE_MAP = {
    "STRING": "STRING",
    "INTEGER": "INT64",
    "DATE": "DATE",
    "TIMESTAMP": "TIMESTAMP",
    "NUMERIC": "NUMERIC",
    "BOOLEAN": "BOOL",
}
MODES = {"REQUIRED", "NULLABLE"}
FIELD_KEYS = {"name", "type", "mode", "description"}


class Column(NamedTuple):
    type: str
    required: bool


def unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"JSON 内でキーが重複しています: {key}")
        result[key] = value
    return result


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs)


def schemas_dir(target: str) -> Path:
    if target not in PROJECT_ENV:
        raise ValueError(f"未対応の対象事業です: {target}")
    return SCHEMAS_ROOT / f"spoke_{target}" / "schemas"


def project_for(target: str) -> str:
    variable = PROJECT_ENV[target]
    project = os.environ.get(variable, "")
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        sys.exit(f"{variable} に対象プロジェクト ID を指定してください")
    variables = (*PROJECT_ENV.values(), "GOOGLE_CLOUD_PROJECT")
    if any(os.environ.get(key) == project for key in variables if key != variable):
        sys.exit(f"{variable} のプロジェクト ID が他の配置先と重複しています")
    return project


def dataset_for(target: str) -> str:
    meta = read_json(schemas_dir(target) / "_dataset.json")
    if not isinstance(meta, dict):
        raise ValueError(f"{target} の _dataset.json の形式が不正です")
    dataset = meta.get("dataset_id")
    if not isinstance(dataset, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", dataset):
        raise ValueError(f"{target} の dataset_id が不正です: {dataset!r}")
    return dataset


def table_schemas(target: str) -> dict[str, dict[str, Column]]:
    directory = schemas_dir(target)
    meta = read_json(directory / "_dataset.json")
    if not isinstance(meta, dict) or set(meta) != {"dataset_id", "location", "description", "tables"}:
        raise ValueError(f"{target} の _dataset.json のキーが不正です")
    declared = meta["tables"]
    if not isinstance(declared, dict) or not declared:
        raise ValueError(f"{target} の _dataset.json にテーブル定義がありません")
    files = {path.stem for path in directory.glob("*.json") if path.name != "_dataset.json"}
    if files != set(declared):
        raise ValueError(f"{target} のスキーマ JSON ファイル一覧が _dataset.json と一致しません")

    tables: dict[str, dict[str, Column]] = {}
    for table in declared:
        raw_fields = read_json(directory / f"{table}.json")
        if not isinstance(raw_fields, list) or not raw_fields:
            raise ValueError(f"{table} のスキーマが非空配列ではありません")
        columns: dict[str, Column] = {}
        for field in raw_fields:
            if not isinstance(field, dict) or set(field) != FIELD_KEYS:
                raise ValueError(f"{table} の列定義キーが不正です: {field!r}")
            name = field["name"]
            raw_type = field["type"]
            mode = field["mode"]
            description = field["description"]
            if (
                not isinstance(name, str)
                or not re.fullmatch(r"\w+", name)
                or name in columns
                or not isinstance(raw_type, str)
                or raw_type not in TYPE_MAP
                or not isinstance(mode, str)
                or mode not in MODES
                or not isinstance(description, str)
                or not description.strip()
            ):
                raise ValueError(f"{table} の未対応または重複した列定義: {field!r}")
            columns[name] = Column(TYPE_MAP[raw_type], mode == "REQUIRED")
        tables[table] = columns
    return tables
