from copy import deepcopy
from unittest.mock import Mock

import pytest

from knowledge_catalog.api import Catalog
from knowledge_catalog.terms import make_plan, validate


class FakeCatalog:
    def __init__(self):
        self.rows = {"terms": [], "categories": [], "entryLinks": []}

    def request(self, path, body=None, **params):
        if body is None:
            return {"name": path, "entryType": "types/entryTypes/bigquery-table"}
        key = path.rsplit("/", 1)[1]
        name = path + "/" + next(iter(params.values()))
        self.rows[key].append({"name": name, **deepcopy(body)})

    def pages(self, path, field, **params):
        if field == "entryLinks":
            return [
                link
                for link in self.rows[field]
                if any(ref["name"] == params["entry"] for ref in link["entryReferences"])
            ]
        return self.rows[field]


@pytest.fixture
def plan():
    columns = {"fact_sample": ["sample_id"]}
    categories = [{"id": "moving-example", "displayName": "引越し-分類"}]
    terms = [
        {
            "id": "sample",
            "category": "moving-example",
            "displayName": "例",
            "description": "例の説明",
            "links": ["fact_sample", "fact_sample.sample_id"],
        },
        {
            "id": "alias",
            "category": "moving-example",
            "displayName": "別名",
            "description": "例の同義語",
            "links": [],
            "synonymOf": "sample",
        },
    ]
    validate(categories, terms, columns, "moving")
    return make_plan(
        FakeCatalog(), "projects/123/locations/us-central1", "example-project", "sample", columns, categories, terms
    )


def test_create_and_resume(plan):
    changes = plan.inspect()
    assert list(map(len, changes)) == [1, 2, 3]
    plan.apply(changes)
    assert not any(plan.inspect())
    links = plan.api.rows["entryLinks"]
    alias = next(r for r in links if r["entryLinkType"].endswith("synonym"))
    alias["entryReferences"].reverse()
    alias["name"] = alias["name"].rsplit("/", 1)[0] + "/another-id"
    assert not any(plan.inspect())
    links.remove(alias)
    assert list(map(len, plan.inspect())) == [0, 0, 1]
    plan.apply(plan.inspect())
    assert not any(plan.inspect())


@pytest.mark.parametrize("field", ["parent", "path", "type", "name", "duplicate"])
def test_mismatch(plan, field):
    plan.apply(plan.inspect())
    link = plan.api.rows["entryLinks"][0]
    if field == "parent":
        plan.api.rows["terms"][0]["parent"] = "other"
    elif field == "duplicate":
        plan.api.rows["entryLinks"].append({**link, "name": "other"})
    else:
        link["entryReferences"][0][field] = "other"
    with pytest.raises(SystemExit):
        plan.inspect()


def test_pages():
    api = Mock()
    api.request.side_effect = [{"terms": [1], "nextPageToken": "next"}, {"terms": [2]}]
    assert list(Catalog.pages(api, "path", "terms")) == [1, 2]
    api.request.assert_called_with("path", pageToken="next")


@pytest.mark.parametrize(
    "data", [{"unreachableLocations": ["moving-example"]}, {"unexpected": []}, {"nextPageToken": "same"}]
)
def test_partial_list(data):
    api = Mock()
    api.request.return_value = data
    with pytest.raises(SystemExit):
        list(Catalog.pages(api, "path", "terms"))


@pytest.mark.parametrize(("target", "counts"), [("moving", [6, 54, 214]), ("ec", [9, 60, 208])])
def test_spoke_definitions(target, counts):
    from knowledge_catalog.deploy import definition_for

    dataset, columns, body = definition_for(target)
    plan = make_plan(
        FakeCatalog(),
        "projects/123/locations/us-central1",
        "example-project",
        dataset,
        columns,
        body["categories"],
        body["terms"],
    )
    assert list(map(len, plan.inspect())) == counts
    assert {field.split(".")[0] for term in body["terms"] for field in term["links"]} == set(columns)
    plan.apply(plan.inspect())
    assert not any(plan.inspect())
    plan.api.rows["entryLinks"].clear()
    plan.api.rows["terms"].pop()
    plan.apply(plan.inspect())
    assert not any(plan.inspect())


@pytest.mark.parametrize(
    ("key", "value"),
    [("displayName", "引越し_契約"), ("displayName", "家電EC-契約"), ("id", "ec-contract"), ("id", "moving_contract")],
)
def test_category_naming(key, value):
    from knowledge_catalog.deploy import definition_for

    _, columns, body = definition_for("moving")
    body["categories"][0][key] = value
    with pytest.raises(SystemExit, match="カテゴリ"):
        validate(body["categories"], body["terms"], columns, "moving")


def test_resource_project():
    from knowledge_catalog.api import normalize_resource

    row = {"name": "projects/example/locations/us-central1", "parent": "projects/other/locations/us-central1"}
    normalize_resource(row, "example", "123")
    assert row == {"name": "projects/123/locations/us-central1", "parent": "projects/other/locations/us-central1"}


@pytest.mark.parametrize("kind", ["definition", "synonym"])
@pytest.mark.parametrize("by_uid", [False, True])
def test_numbered_system_type(plan, kind, by_uid):
    from knowledge_catalog.links import TYPE_ROOT

    plan.apply(plan.inspect())
    official = TYPE_ROOT + kind
    numbered = f"projects/456/locations/global/entryLinkTypes/{kind}"
    for link in plan.api.rows["entryLinks"]:
        if link["entryLinkType"] == official:
            link["entryLinkType"] = numbered
    plan.api.request = Mock(
        side_effect=[{"name": official, "uid": "same"}, {"name": numbered, "uid": "same"}]
        if by_uid
        else [{"name": numbered}]
    )
    assert not any(plan.inspect())
    assert plan.api.request.call_count == (2 if by_uid else 1)
    assert all(link["entryLinkType"].startswith(TYPE_ROOT) for link in plan.links.values())


@pytest.mark.parametrize("uid", [None, "", "different"])
def test_reject_unverified_type(plan, uid):
    from knowledge_catalog.links import TYPE_ROOT

    plan.apply(plan.inspect())
    numbered = "projects/456/locations/global/entryLinkTypes/definition"
    plan.api.rows["entryLinks"][0]["entryLinkType"] = numbered
    plan.api.request = Mock(
        side_effect=[
            {"name": TYPE_ROOT + "definition", "uid": "expected" if uid else uid},
            {"name": numbered, "uid": uid},
        ]
    )
    with pytest.raises(SystemExit, match="システム種別"):
        plan.inspect()


def test_reject_second_project_for_same_kind(plan):
    plan.apply(plan.inspect())
    rows = plan.api.rows["entryLinks"]
    for row, number in zip(rows[:2], ["456", "789"], strict=True):
        row["entryLinkType"] = f"projects/{number}/locations/global/entryLinkTypes/definition"
    plan.api.request = Mock(return_value={"name": rows[0]["entryLinkType"]})
    with pytest.raises(SystemExit, match="システム種別"):
        plan.inspect()
