import argparse
from pathlib import Path

from bigquery.table.deploy import PROJECT_ENV, dataset_ddl, deploy, project_for

DEFINITIONS_DIR = Path(__file__).parent / "definitions"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True, choices=PROJECT_ENV)
    parser.add_argument("--dry-run", action="store_true", help="Graph の DDL を実行せずに検証する")
    args = parser.parse_args()
    dataset = dataset_ddl(args.target).stem
    definition = DEFINITIONS_DIR / args.target / f"{dataset}.ddl.sql"
    deploy(project_for(args.target), definition, args.dry_run)


if __name__ == "__main__":
    main()
