import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from string import Template

DEFINITIONS_DIR = Path(__file__).parent / "definitions"
PROJECT_ENV = {"ec": "EC_PROJECT_ID", "moving": "MOVING_PROJECT_ID", "hub": "GOOGLE_CLOUD_PROJECT"}


def project_for(target: str) -> str:
    variable = PROJECT_ENV[target]
    project = os.environ.get(variable, "")
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        sys.exit(f"{variable} に対象プロジェクト ID を指定してください")
    if any(os.environ.get(key) == project for key in PROJECT_ENV.values() if key != variable):
        sys.exit(f"{variable} のプロジェクト ID が他の配置先と重複しています")
    return project


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True, choices=PROJECT_ENV)
    args = parser.parse_args()
    project = project_for(args.target)
    definitions = sorted((DEFINITIONS_DIR / args.target).glob("*.sql"))
    if not definitions:
        sys.exit(f"{args.target} の SQL 定義がありません")
    for definition in definitions:
        sql = Template(definition.read_text()).substitute(PROJECT_ID=project)
        subprocess.run(
            ["bq", f"--project_id={project}", "--location=us-central1", "query", "--use_legacy_sql=false"],
            input=sql,
            text=True,
            check=True,
        )


if __name__ == "__main__":
    main()
