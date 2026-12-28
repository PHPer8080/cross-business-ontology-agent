import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from string import Template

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


def deploy(project: str, definition: Path, dry_run: bool) -> None:
    sql = Template(definition.read_text(encoding="utf-8")).substitute(PROJECT_ID=project)
    command = ["bq", f"--project_id={project}", "--location=us-central1", "query", "--use_legacy_sql=false"]
    statements = [sql]
    if dry_run:
        command.append("--dry_run")
        # 既存名との衝突を避け、最初の DDL で検証が終わらないよう 1 文ずつ送る。
        sql = re.sub(r"^(CREATE (?:SCHEMA|TABLE|PROPERTY GRAPH) `[^`]+)`", r"\1_dry_run`", sql, flags=re.M)
        statements = re.split(r"(?<=;)\s*(?=CREATE )", sql)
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
