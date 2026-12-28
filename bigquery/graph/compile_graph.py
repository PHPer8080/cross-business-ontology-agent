import argparse
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from bigquery.graph.deploy import DEFINITIONS_DIR
from bigquery.table.deploy import PROJECT_ENV, dataset_ddl

TYPES = {
    "STRING": "string",
    "INT64": "integer",
    "DATE": "date",
    "TIMESTAMP": "timestamp",
    "NUMERIC": "numeric",
    "BOOL": "boolean",
}
# gm 0.7.0 は非主キーへの参照を表現できない。1 版固定で一意性を検査した業務キーだけを使う。
ENDPOINTS = {
    "bridge_household_member": {
        "household_id": ("dim_household", "household_sk", "household_id"),
        "household_member_id": ("dim_member", "member_sk", "household_member_id"),
    },
    "bridge_account_merge": {
        "merged_from_id": ("dim_account", "account_sk", "customer_id"),
        "merged_to_id": ("dim_account", "account_sk", "customer_id"),
    },
}


def gm(*args):
    result = subprocess.run([os.environ.get("GM", "gm"), *args], check=True, text=True, stdout=subprocess.PIPE)
    if "FILL_IN" in result.stdout:
        raise ValueError("OWL の変換結果に未解決の項目があります")
    return result.stdout


def schema(ddl):
    return {
        table: dict(re.findall(r"^  (\w+) (\w+) ", fields, re.M))
        for table, fields in re.findall(r"CREATE TABLE `[^`]+\.(\w+)` \(\n(.*?)\n\)", ddl, re.S)
    }


def enrich(ontology, binding, tables):
    nodes = {node["name"] for node in ontology["entities"]}
    edges = {edge["name"]: edge for edge in ontology["relationships"]}
    if nodes != {node["name"] for node in binding["entities"]} or set(edges) != {
        edge["name"] for edge in binding["relationships"]
    }:
        raise ValueError("OWL と binding の要素が一致しません")
    for element in binding["entities"] + binding["relationships"]:
        table = element["source"]
        for prop in element["properties"]:
            if prop["column"] not in tables[table]:
                raise ValueError(f"{table} の列が DDL にありません")
    # OWL の object property から取り込めない辺属性と行の識別子を補う。
    for spec in binding["relationships"]:
        table = spec["source"]
        edge = edges[spec["name"]]
        edge["properties"] = [
            {"name": p["name"], "type": TYPES[tables[table][p["column"]]]} for p in spec["properties"]
        ]
        if table == "bridge_household_member":
            edge["keys"] = {"additional": ["valid_from"]}
        elif table != "fact_assignment":
            # 結合先の列を含めると注文明細の注文 ID が重複し、任意の外部キーも混入する。
            edge["keys"] = {"primary": spec["from_columns"]}


def read_measures(text):
    groups = {}
    current = None
    for line in text.splitlines():
        if line.startswith("-- "):
            current = line[3:]
            groups.setdefault(current, [])
        elif current and re.fullmatch(r"MEASURE\([^;]+\) AS [a-z_]+", line):
            groups[current].append(line)
        else:
            raise ValueError("measure 定義の形式が不正です")
    return groups


def render(raw, dataset, tables, measures):
    header, nodes, edges = raw.partition("  EDGE TABLES (")
    if not nodes or not header.startswith(f"CREATE PROPERTY GRAPH {dataset}\n") or raw.count(";") != 1:
        raise ValueError("gm compile の出力形式が異なります")
    prefix = "${PROJECT_ID}." + dataset + "."
    header = header.replace(f"CREATE PROPERTY GRAPH {dataset}\n", f"CREATE PROPERTY GRAPH `{prefix}{dataset}_graph`\n")
    for table, expressions in measures.items():
        pattern = rf"(LABEL {re.escape(table)} PROPERTIES \()([^)]+)\)"

        def append_measures(match, expressions=expressions):
            fields = [s.strip() for s in match[2].split(",")]
            return match[1] + "\n        " + ",\n        ".join(fields + expressions) + "\n      )"

        header, count = re.subn(pattern, append_measures, header)
        if count != 1 or not expressions:
            raise ValueError(f"{table} の measure 配置先が不正です")
    for bridge, mapping in ENDPOINTS.items():
        if bridge not in tables:
            continue
        for column, (node, old, new) in mapping.items():
            before = f"KEY ({column}) REFERENCES {node} ({old})"
            if edges.count(before) != 1 or tables[bridge][column] != tables[node][new]:
                raise ValueError(f"{bridge}.{column} の業務キー参照を確認してください")
            edges = edges.replace(before, f"KEY ({column}) REFERENCES {node} ({new})")
    sql = header + nodes + edges
    sources = set(re.findall(r"^    (\w+) AS ", sql, re.M))
    if sources != set(tables) or "PROPERTIES ()" in sql:
        raise ValueError("テーブル一覧の差異または空のプロパティがあります")
    return re.sub(r"^    (\w+) AS ", lambda m: f"    `{prefix}{m[1]}` AS ", sql, flags=re.M)


def compile_graph(target, check):
    ddl = dataset_ddl(target)
    dataset = ddl.stem
    tables = schema(ddl.read_text())
    base = DEFINITIONS_DIR / target / dataset
    binding_path = base.with_suffix(".binding.yaml")
    binding = yaml.safe_load(binding_path.read_text())
    if binding["target"] != {"backend": "bigquery", "project": "${PROJECT_ID}", "dataset": dataset}:
        raise ValueError("binding の配置先が異なります")
    namespace = f"https://example.invalid/{dataset}#"
    ontology = yaml.safe_load(gm("import-owl", base.with_suffix(".ttl"), "--include-namespace", namespace))
    enrich(ontology, binding, tables)
    content = yaml.safe_dump(ontology, allow_unicode=True, sort_keys=False, width=120)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / (dataset + ".ontology.yaml")
        path.write_text(content)
        gm("validate", path)
        gm("validate", binding_path, "--ontology", path)
        raw = gm("compile", binding_path, "--ontology", path)
    measures = read_measures(base.with_suffix(".measures.sql").read_text())
    sql = render(raw, dataset, tables, measures)
    for suffix, text in [(".ontology.yaml", content), (".ddl.sql", sql)]:
        output = base.with_suffix(suffix)
        if check:
            if not output.exists() or output.read_text() != text:
                raise ValueError(f"{output.name} を再生成してください")
        else:
            output.write_text(text)
    print(
        f"{dataset}  ノード {len(ontology['entities'])}  辺 {len(ontology['relationships'])}  "
        f"measure {sum(map(len, measures.values()))}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=PROJECT_ENV, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    compile_graph(args.target, args.check)
