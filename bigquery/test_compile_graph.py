import re

import pytest

from bigquery.compile_graph import read_measures, schema
from bigquery.deploy import DEFINITIONS_DIR


@pytest.mark.parametrize(("target", "edges", "measures"), [("moving", 12, 3), ("ec", 11, 2)])
def test_graph(target, edges, measures):
    directory = DEFINITIONS_DIR / target
    (ddl,) = directory.glob("*.sql")
    tables = schema(ddl.read_text())
    graph = directory / "graph" / ddl.stem
    sql = graph.with_suffix(".ddl.sql").read_text()
    prefix = "${PROJECT_ID}." + ddl.stem + "."
    assert sql.startswith(f"CREATE PROPERTY GRAPH `{prefix}{ddl.stem}_graph`\n")
    assert sql.count(";") == 1
    assert "PROPERTIES ()" not in sql and "FILL_IN" not in sql
    assert not re.search(r"phone|email|address|(?:member|worker|contractor|corporation|account)_name", sql)
    assert sql.count("MEASURE(") == measures
    chunks = re.split(r"^    `" + re.escape(prefix) + r"(\w+)` AS (\w+)\n", sql, flags=re.M)
    assert len(chunks) == 1 + 3 * (8 + edges)
    assert set(chunks[1::3]) == set(tables)
    assert len(set(chunks[2::3])) == 8 + edges
    if target == "moving":
        labels = dict(zip(chunks[2::3], chunks[3::3], strict=True))
        for date in ("contract_date", "original_work_date", "cancelled_date"):
            assert f"contract_to_{date}" not in labels
            assert re.search(rf"^ +{date},$", labels["fact_contract"], re.M)
        for edge, column in (("contract_to_work_date", "work_date"), ("quote_to_quote_date", "quote_date")):
            assert f"DESTINATION KEY ({column}) REFERENCES dim_date (calendar_date)" in labels[edge]
    for table, alias, block in zip(chunks[1::3], chunks[2::3], chunks[3::3], strict=True):
        key = re.match(r"\s+KEY \(([^)]+)\)", block)[1].split(", ")
        assert len(key) == len(set(key))
        assert set(key) <= tables[table].keys()
        refs = re.findall(r"(?:SOURCE|DESTINATION) KEY \(([^)]+)\) REFERENCES (\w+) \(([^)]+)\)", block)
        if not refs:
            assert table == alias
            continue
        assert len(refs) == 2
        for local, node, remote in refs:
            for a, b in zip(local.split(", "), remote.split(", "), strict=True):
                assert tables[table][a] == tables[node][b]
        if table == "bridge_household_member":
            assert key == ["household_id", "household_member_id", "valid_from"]
        elif table == "fact_assignment":
            assert key == ["contract_id", "worker_sk"]
            assert "home_branch_sk" in block and "service_branch_sk" in block
        else:
            assert key == refs[0][0].split(", ")
        if table == "fact_order_line":
            assert key == ["order_id", "line_no"]
        if table == "bridge_account_merge":
            assert refs == [
                ("merged_from_id", "dim_account", "customer_id"),
                ("merged_to_id", "dim_account", "customer_id"),
            ]


def test_measure_rejects_statement():
    with pytest.raises(ValueError):
        read_measures("-- sample\nMEASURE(COUNT(id)) AS records;")
