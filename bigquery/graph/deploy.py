import argparse
import re
import subprocess
from pathlib import Path
from string import Template

from bigquery.common import PROJECT_ENV, dataset_for, project_for

DEFINITIONS_DIR = Path(__file__).parent / "definitions"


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
        header = re.match(r"CREATE\s+PROPERTY\s+GRAPH\s+`[^`]+`", statement, re.I)
        if not header:
            raise ValueError("検証対象の DDL は CREATE PROPERTY GRAPH に限ります")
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
    parser.add_argument("--dry-run", action="store_true", help="Graph の DDL を実行せずに検証する")
    args = parser.parse_args()
    dataset = dataset_for(args.target)
    definition = DEFINITIONS_DIR / args.target / f"{dataset}.ddl.sql"
    deploy(project_for(args.target), definition, args.dry_run)


if __name__ == "__main__":
    main()
