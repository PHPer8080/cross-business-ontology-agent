import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from bigquery.deploy import DEFINITIONS_DIR as DDL_DIR
from bigquery.deploy import PROJECT_ENV, project_for
from knowledge_catalog.api import Catalog
from knowledge_catalog.terms import make_plan, validate

DEFINITIONS_DIR = Path(__file__).parent / "definitions"
LOCATION = "us-central1"


def definition_for(target: str) -> tuple[str, dict, dict]:
    files = list((DDL_DIR / target).glob("*.sql"))
    if len(files) != 1:
        sys.exit("対象の DDL は 1 ファイル必要です")
    ddl = files[0].read_text(encoding="utf-8")
    dataset = files[0].stem
    definition = DEFINITIONS_DIR / target / f"{dataset}.json"
    if list(definition.parent.glob("*.json")) != [definition] or definition.is_symlink():
        sys.exit("用語集の定義と DDL のファイル名が一致しません")
    schema = "${PROJECT_ID}." + dataset
    schemas = re.findall(r"CREATE SCHEMA `([^`]+)`", ddl)
    tables = re.findall(r"CREATE TABLE `([^`]+)`", ddl)
    if schemas != [schema] or f"location='{LOCATION}'" not in ddl.split(";", 1)[0]:
        sys.exit("DDL の配置先が一致しません")
    if (
        not tables
        or len(set(tables)) != ddl.count("CREATE TABLE")
        or any(not re.fullmatch(re.escape(schema) + r"\.[a-z0-9_]+", name) for name in tables)
    ):
        sys.exit("DDL のテーブル定義を確認してください")
    body = json.loads(definition.read_text(encoding="utf-8"))
    columns = {
        name.split(".")[-1]: re.findall(r"^  (\w+) \w+ ", fields, re.M)
        for name, fields in re.findall(r"CREATE TABLE `([^`]+)` \(\n(.*?)\n\)", ddl, re.S)
    }
    if len(columns) != len(tables) or not all(columns.values()):
        sys.exit("DDL の列を確認できません")
    if isinstance(body, dict) and body.keys() == {"displayName", "description", "categories", "terms"}:
        validate(body["categories"], body["terms"], columns, target)
        header = {key: body[key] for key in ("displayName", "description")}
    else:
        header = body
    if (
        not isinstance(header, dict)
        or header.keys() != {"displayName", "description"}
        or not all(isinstance(value, str) and value.strip() for value in header.values())
    ):
        sys.exit("用語集には displayName と description のみを指定してください")
    return dataset, columns, body


def read_json(command: list[str]) -> dict | list:
    output = subprocess.run(command, check=True, capture_output=True, text=True).stdout
    return json.loads(output)


def check_dataset(project: str, dataset: str, tables: set[str]) -> None:
    bq = ["bq", f"--project_id={project}", f"--location={LOCATION}", "--format=json"]
    resource = f"{project}:{dataset}"
    info = read_json([*bq, "show", "--dataset", resource])
    ref = {"projectId": project, "datasetId": dataset}
    if not isinstance(info, dict) or info.get("datasetReference") != ref or info.get("location") != LOCATION:
        sys.exit("データセットのプロジェクト・名前・リージョンが一致しません")
    # 余分な表も検出できるように、期待件数より 1 件多く要求する。
    rows = read_json([*bq, "ls", f"--max_results={len(tables) + 1}", resource])
    if not isinstance(rows, list) or len(rows) != len(tables):
        sys.exit("DDL とテーブル数が一致しません")
    for row in rows:
        if not isinstance(row, dict) or row.get("type") != "TABLE":
            sys.exit("通常のテーブル以外が含まれています")
        table = row.get("tableReference")
        if not isinstance(table, dict) or not ref.items() <= table.items():
            sys.exit("テーブルの配置先が一致しません")
    if {row["tableReference"].get("tableId") for row in rows} != tables:
        sys.exit("DDL とテーブル名が一致しません")


def check_glossary(project: str, glossary: str, body: dict[str, str]) -> bool:
    rows = read_json(
        ["gcloud", "dataplex", "glossaries", "list", f"--project={project}", f"--location={LOCATION}", "--format=json"]
    )
    if not isinstance(rows, list):
        sys.exit("用語集一覧を確認できません")
    found = False
    project_number = None
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            sys.exit("用語集のリソース名を取得できません")
        match = re.fullmatch(rf"projects/([^/]+)/locations/{LOCATION}/glossaries/([^/]+)", row["name"])
        if not match:
            sys.exit("用語集の配置先が一致しません")
        # API がプロジェクト ID を番号に正規化した場合も配置先を照合する。
        if match[1].isdigit() and project_number is None:
            info = read_json(["gcloud", "projects", "describe", project, "--format=json(projectNumber)"])
            if not isinstance(info, dict) or not str(info.get("projectNumber")).isdigit():
                sys.exit("プロジェクト番号を確認できません")
            project_number = str(info["projectNumber"])
        if match[1] not in (project, project_number):
            sys.exit("用語集のプロジェクトが一致しません")
        if match[2] == glossary:
            if found or any(row.get(key) != value for key, value in body.items()):
                sys.exit("既存の用語集に差異があります。上書きしません")
            found = True
    return found


def main() -> None:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--target", required=True, choices=PROJECT_ENV)
    parser.add_argument("--deploy", action="store_true")
    args = parser.parse_args()
    project = project_for(args.target)
    dataset, columns, body = definition_for(args.target)
    categories = body.pop("categories", [])
    terms = body.pop("terms", [])
    tables = set(columns)
    glossary = dataset.replace("_", "-")
    check_dataset(project, dataset, tables)
    command = ["gcloud", "dataplex", "glossaries"]
    flags = [f"--project={project}", f"--location={LOCATION}"]
    print(f"{args.target} / {LOCATION} / {dataset}（{len(tables)} 表）/ {glossary}")
    exists = check_glossary(project, glossary, body)
    print("既存の用語集と一致" if exists else "用語集は未作成")
    plan = None
    if terms:
        for table, fields in columns.items():
            data = read_json(
                [
                    "bq",
                    f"--project_id={project}",
                    f"--location={LOCATION}",
                    "--format=json",
                    "show",
                    f"{project}:{dataset}.{table}",
                ]
            )
            ref = {"projectId": project, "datasetId": dataset, "tableId": table}
            if (
                data["tableReference"] != ref
                or data["type"] != "TABLE"
                or [field["name"] for field in data["schema"]["fields"]] != fields
            ):
                sys.exit(f"{table} の参照先または列が一致しません")
        info = read_json(["gcloud", "projects", "describe", project, "--format=json(projectNumber)"])
        number = str(info["projectNumber"])
        if not number.isdigit():
            sys.exit("プロジェクト番号が不正です")
        plan = make_plan(
            Catalog(project, number),
            f"projects/{number}/locations/{LOCATION}",
            project,
            dataset,
            columns,
            categories,
            terms,
        )
        changes = plan.inspect() if exists else (plan.categories, plan.terms, plan.links)
        groups, words, links = map(len, changes)
        print(f"追加予定　カテゴリ {groups} 件、用語 {words} 件、リンク {links} 件")
    if not args.deploy:
        return
    if not exists:
        subprocess.run(
            [
                *command,
                "create",
                glossary,
                *flags,
                f"--display-name={body['displayName']}",
                f"--description={body['description']}",
            ],
            check=True,
            capture_output=True,
        )
        if not check_glossary(project, glossary, body):
            sys.exit("作成後の用語集を確認できません")
        print("作成後の用語集と一致")
        if plan:
            changes = plan.inspect()
    if plan:
        if any(changes):
            plan.apply(changes)
        print("カテゴリ・用語・Entry Link の照合完了")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"{error.cmd[0]} の実行失敗（終了コード {error.returncode}）。権限と接続先を確認してください")
    except (OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError):
        sys.exit("定義ファイル、CLI または JSON 応答を確認してください")
