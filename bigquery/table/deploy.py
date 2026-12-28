import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from string import Template
from typing import NamedTuple

DEFINITIONS_DIR = Path(__file__).parent / "definitions"
PROJECT_ENV = {"ec": "EC_PROJECT_ID", "moving": "MOVING_PROJECT_ID"}


def project_for(target: str) -> str:
    variable = PROJECT_ENV[target]
    project = os.environ.get(variable, "")
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        sys.exit(f"{variable} に対象プロジェクト ID を指定してください")
    variables = (*PROJECT_ENV.values(), "GOOGLE_CLOUD_PROJECT")
    if any(os.environ.get(key) == project for key in variables if key != variable):
        sys.exit(f"{variable} のプロジェクト ID が他の配置先と重複しています")
    return project


def dataset_ddl(target: str) -> Path:
    files = list((DEFINITIONS_DIR / target).glob("*.sql"))
    if len(files) != 1:
        sys.exit(f"{target} のデータセット定義は 1 ファイル必要です")
    return files[0]


class Column(NamedTuple):
    type: str
    required: bool


def schema(ddl: str) -> dict[str, dict[str, Column]]:
    # 配備用 DDL は 1 行 1 列。未知の書式を読み飛ばすと Graph と全件検査の両方から列が消える。
    tables = {}
    for statement in re.split(r"\bCREATE\s+TABLE\b", ddl, flags=re.I)[1:]:
        match = re.match(r"\s+`[^`]+\.(\w+)`\s*\(\n(.*?)\n\)", statement, re.S)
        if not match or match[1] in tables:
            raise ValueError("テーブル定義の書式または名前が不正です")
        table, body = match.groups()
        columns = {}
        for line in body.splitlines():
            field = re.fullmatch(
                r"\s*(\w+) (STRING|INT64|DATE|TIMESTAMP|NUMERIC|BOOL)( NOT NULL)? OPTIONS\(description='[^']*'\),?",
                line,
            )
            if not field or field[1] in columns:
                raise ValueError(f"{table} の未対応または重複した列定義: {line}")
            columns[field[1]] = Column(field[2], bool(field[3]))
        if not columns:
            raise ValueError(f"{table} に列がありません")
        tables[table] = columns
    if not tables:
        raise ValueError("テーブル定義がありません")
    return tables


def dry_run_statements(sql: str) -> list[str]:
    # BigQuery の dry run は最初の DDL で終了する。説明文・識別子・コメント中の区切りは無視する。
    statements = []
    start = 0
    tokens = r"""--[^\n]*|#[^\n]*|/\*.*?\*/|'''|'[^'\\\n]*'|`[^`\\\n]*`|["'`]|/\*|;|\Z"""
    for token in re.finditer(tokens, sql, re.S):
        if token[0] in ("'''", "'", '"', "`", "/*"):
            raise ValueError("DDL の引用符またはコメントが未対応の形式です")
        if token[0] not in (";", ""):
            if token[0].startswith(("--", "#", "/*")) and not sql[start : token.start()].strip():
                start = token.end()
            continue
        statement = sql[start : token.end()].strip()
        start = token.end()
        if not statement:
            continue
        header = re.match(r"CREATE\s+(?:SCHEMA|TABLE|PROPERTY\s+GRAPH)\s+`[^`]+`", statement, re.I)
        if not header:
            raise ValueError("検証対象の DDL は CREATE SCHEMA、TABLE、PROPERTY GRAPH に限ります")
        statements.append(header[0][:-1] + "_dry_run`" + statement[header.end() :])
    if not statements:
        raise ValueError("検証対象の DDL がありません")
    return statements


def deploy(project: str, definition: Path, dry_run: bool) -> None:
    sql = Template(definition.read_text(encoding="utf-8")).substitute(PROJECT_ID=project)
    command = ["bq", f"--project_id={project}", "--location=us-central1", "query", "--use_legacy_sql=false"]
    statements = [sql]
    if dry_run:
        command.append("--dry_run")
        statements = dry_run_statements(sql)
    for statement in statements:
        subprocess.run(command, input=statement, text=True, check=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True, choices=PROJECT_ENV)
    parser.add_argument("--dry-run", action="store_true", help="DDL を実行せずに検証する")
    args = parser.parse_args()
    deploy(project_for(args.target), dataset_ddl(args.target), args.dry_run)


if __name__ == "__main__":
    main()
