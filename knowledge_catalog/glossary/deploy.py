import argparse
import hashlib
import json
import re
import subprocess
import sys
from functools import cache
from pathlib import Path

import requests

from bigquery.table.deploy import project_for

DEFINITIONS_DIR = Path(__file__).parent / "definitions"
LOCATION = "us-central1"
API = "https://dataplex.googleapis.com/v1"
SYSTEM = "projects/dataplex-types/locations/global"
TYPE_ROOT = f"{SYSTEM}/entryLinkTypes/"


def require(condition, message):
    if not condition:
        sys.exit(message)


def unique_keys(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "JSON 内でキーが重複しています")
    return result


def resources(body, glossary):
    def attributes(item):
        name, description = item["displayName"], item["description"]
        require(name.strip() and description.strip(), "表示名と説明が必要です")
        return {"displayName": name, "description": description}

    result = {"": {glossary.rsplit("/", 1)[1]: attributes(body)}}
    for kind in ("categories", "terms"):
        items = {}
        for item in body[kind]:
            key = item["id"]
            require(
                key not in items and re.fullmatch("[a-z]+(-[a-z]+)*", key) and len(key) <= 63, f"ID が不正です {key}"
            )
            parent = glossary
            if kind == "terms":
                require(item["category"] in result["categories"], f"{key} の所属カテゴリが不明です")
                parent += "/categories/" + item["category"]
            items[key] = dict(attributes(item), parent=parent)
        require(
            items and len({v["displayName"] for v in items.values()}) == len(items),
            f"{kind} が空か表示名が重複しています",
        )
        result[kind] = items
    return result


def catalog(session, path, body=None, **params):
    response = session.request(
        "GET" if body is None else "POST", f"{API}/{path}", params=params, json=body, timeout=30, allow_redirects=False
    )
    require(200 <= response.status_code < 300, f"Knowledge Catalog API HTTP {response.status_code}")
    return response.json()


def link_key(link):
    refs = link["entryReferences"]
    ends = sorted((ref.get("type", "UNSPECIFIED"), ref["name"], ref.get("path", "")) for ref in refs)
    return link["entryLinkType"], tuple(ends)


def expected_links(session, table_path, term_path, terms, links, normalize):
    definitions, synonyms = links["definition"], links["synonym"]
    require(set(links) == {"definition", "synonym"}, "Entry Link の種別が不正です")
    require(
        definitions.keys().isdisjoint(synonyms) and definitions.keys() | synonyms.keys() == terms.keys(),
        "各用語を definition または synonym の一方に指定してください",
    )
    wanted = {}

    def add(kind, refs):
        body = {"entryLinkType": TYPE_ROOT + kind, "entryReferences": refs}
        # 配備済みのリンク ID と同じ端点順・ハッシュ形式を維持する。
        key = kind + "-" + hashlib.sha256(repr(link_key(body)).encode()).hexdigest()[:24]
        require(key not in wanted, "Entry Link が重複しています")
        wanted[key] = body

    @cache
    def table_entry(table):
        name = table_path + table
        entry = catalog(session, name, view="CUSTOM", aspectTypes=f"{SYSTEM}/aspectTypes/schema")
        require(normalize(entry["name"]) == name, f"{table} の登録先が異なります")
        require(entry["entryType"].endswith("/entryTypes/bigquery-table"), f"{table} はテーブルではありません")
        (schema,) = entry["aspects"].values()
        return name, {field["name"] for field in schema["data"]["fields"]}

    for term, fields in definitions.items():
        require(isinstance(fields, list) and fields, f"{term} のリンク先がありません")
        for field in fields:
            require(re.fullmatch(r"\w+(\.\w+)?", field), f"リンク先が不正です {field}")
            table, _, column = field.partition(".")
            name, columns = table_entry(table)
            source = {"name": name, "type": "SOURCE"}
            if column:
                require(column in columns, f"列が見つかりません {field}")
                source["path"] = f"Schema.{column}"
            add("definition", [source, {"name": term_path + term, "type": "TARGET"}])
    for alias, term in synonyms.items():
        require(term in definitions and terms[alias]["parent"] == terms[term]["parent"], f"{alias} の参照先が不正です")
        add("synonym", [{"name": term_path + key, "type": "UNSPECIFIED"} for key in sorted((alias, term))])
    return wanted


def lookup_links(session, root, entry):
    params = {"entry": entry}
    seen = set()
    while True:
        page = catalog(session, f"{root}:lookupEntryLinks", **params)
        require(
            not page.get("unreachableLocations")
            and page.keys() <= {"entryLinks", "nextPageToken", "unreachableLocations"},
            "Entry Link 一覧が不完全です",
        )
        yield from page.get("entryLinks", [])
        token = page.get("nextPageToken")
        if not token:
            return
        require(token not in seen, "Entry Link のページが重複しています")
        seen.add(token)
        params["pageToken"] = token


def missing_links(session, root, term_path, terms, wanted, normalize):
    @cache
    def verified_type(name):
        kind = name.rsplit("/", 1)[-1]
        official = TYPE_ROOT + kind
        if name != official:
            # システム種別がプロジェクト番号で返る場合は同じリソースか照合する。
            require(
                re.fullmatch(rf"projects/[0-9]+/locations/global/entryLinkTypes/{kind}", name),
                "リンク種別の配置先が不正です",
            )
            resource = catalog(session, official)
            if resource["name"] != name:
                require(
                    resource["uid"] and resource["uid"] == catalog(session, name)["uid"],
                    "リンク種別の UID が異なります",
                )
        return official

    expected = {link_key(body): key for key, body in wanted.items()}
    found = {}
    for term in terms:
        for link in lookup_links(session, root, term_path + term):
            if link["entryLinkType"].rsplit("/", 1)[-1] not in ("definition", "synonym"):
                continue
            link["entryLinkType"] = verified_type(link["entryLinkType"])
            for ref in link["entryReferences"]:
                ref["name"] = normalize(ref["name"])
            key = expected.get(link_key(link))
            name = normalize(link["name"])
            actual = name.rsplit("/", 1)[-1]
            require(key and (actual not in wanted or key == actual), "定義外の Entry Link または端点の差異があります")
            require(found.setdefault(key, name) == name, "同じ Entry Link が複数あります")
    return {key: item for key, item in wanted.items() if key not in found}


def deploy(session, target, project, root, apply):
    files = list((DEFINITIONS_DIR / target).glob("*.json"))
    require(len(files) == 1 and not files[0].is_symlink(), "対象事業の用語集 JSON が 1 件必要です")
    dataset = files[0].stem
    require(re.fullmatch(rf"[a-z][a-z0-9_]*_{target}", dataset), "データセット名と対象事業が異なります")
    body = json.loads(files[0].read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    key = dataset.replace("_", "-")
    glossary = f"{root}/glossaries/{key}"
    term_path = f"{root}/entryGroups/@dataplex/entries/{glossary}/terms/"
    group = f"{root}/entryGroups/@bigquery/entries"
    table_path = f"{group}/bigquery.googleapis.com/projects/{project}/datasets/{dataset}/tables/"

    def normalize(name):
        return name.replace(f"projects/{project}/locations/{LOCATION}/", root + "/")

    def command(kind, *args):
        cmd = ["gcloud", "dataplex", "glossaries"]
        if kind:
            cmd.append(kind)
            args = (*args, f"--glossary={key}")
        return [*cmd, *args, f"--project={project}", f"--location={LOCATION}"]

    def missing(kind):
        parent = f"{glossary}/{kind}" if kind else f"{root}/glossaries"
        rows = json.loads(subprocess.check_output(command(kind, "list", "--format=json"), text=True))
        require(isinstance(rows, list), "用語集の一覧を確認できません")
        pending = wanted[kind].copy()
        for row in rows:
            name = normalize(row["name"])
            identifier = name.rsplit("/", 1)[-1]
            if not kind and identifier != key:
                continue
            require(
                name == f"{parent}/{identifier}" and identifier in pending,
                "配置先、管理対象または重複を確認してください",
            )
            for field, value in pending.pop(identifier).items():
                actual = normalize(row[field]) if field == "parent" else row.get(field)
                require(actual == value, f"{identifier} の {field} に差異があります。上書きしません")
        return pending

    wanted = resources(body, glossary)
    links = expected_links(session, table_path, term_path, wanted["terms"], body["entryLinks"], normalize)
    create = missing("")
    groups = wanted["categories"] if create else missing("categories")
    words = wanted["terms"] if create else missing("terms")
    existing = wanted["terms"].keys() - words.keys()
    pending = missing_links(session, root, term_path, existing, links, normalize)
    print(f"{target} / {LOCATION} / {dataset} / {key}")
    print("用語集は未作成" if create else "既存の用語集と一致")
    print(f"追加予定　カテゴリ {len(groups)} 件、用語 {len(words)} 件、リンク {len(pending)} 件")
    if not apply:
        return
    for kind, items in [("", create), ("categories", groups), ("terms", words)]:
        for identifier, item in items.items():
            options = [f"--{k if k != 'displayName' else 'display-name'}={v}" for k, v in item.items()]
            subprocess.run(command(kind, "create", identifier, *options), check=True)
        if items:
            require(not missing(kind), f"{kind or '用語集'} の反映を確認できません")
    if words:
        pending = missing_links(session, root, term_path, wanted["terms"], links, normalize)
    for identifier, link in pending.items():
        group = "@bigquery" if identifier.startswith("definition-") else "@dataplex"
        catalog(session, f"{root}/entryGroups/{group}/entryLinks", link, entryLinkId=identifier)
    if pending:
        require(
            not missing_links(session, root, term_path, wanted["terms"], links, normalize),
            "未反映の Entry Link があります",
        )
    print("用語集・カテゴリ・用語・Entry Link の照合完了")


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--target", required=True, choices=("ec", "moving"))
    parser.add_argument("--deploy", action="store_true")
    args = parser.parse_args()
    project = project_for(args.target)
    number = subprocess.check_output(
        ["gcloud", "projects", "describe", project, "--format=value(projectNumber)"], text=True
    ).strip()
    require(number.isdigit(), "プロジェクト番号が不正です")
    with requests.Session() as session:
        token = subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True).strip()
        session.headers["Authorization"] = "Bearer " + token
        deploy(session, args.target, project, f"projects/{number}/locations/{LOCATION}", args.deploy)


if __name__ == "__main__":
    main()
