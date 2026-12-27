import json
import subprocess
import sys
from unittest.mock import Mock

import pytest

from knowledge_catalog import deploy


@pytest.fixture
def cli(monkeypatch):
    for key in deploy.PROJECT_ENV.values():
        monkeypatch.delenv(key, raising=False)
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    return run


def response(data):
    return subprocess.CompletedProcess([], 0, stdout=json.dumps(data))


def setup_target(monkeypatch, target="hub", write=True):
    project = f"example-{target}"
    monkeypatch.setenv(deploy.PROJECT_ENV[target], project)
    monkeypatch.setattr(sys, "argv", ["deploy", "--target", target] + (["--deploy"] if write else []))
    dataset, tables, body = deploy.definition_for(target)
    ref = {"projectId": project, "datasetId": dataset}
    info = {"datasetReference": ref, "location": "us-central1"}
    rows = [{"tableReference": {**ref, "tableId": table}, "type": "TABLE"} for table in tables]
    name = f"projects/{project}/locations/us-central1/glossaries/{dataset.replace('_', '-')}"
    return info, rows, {"name": name, **body}


@pytest.mark.parametrize(("target", "size"), [("hub", 2), ("moving", 10), ("ec", 9)])
@pytest.mark.parametrize("write", [False, True])
def test_missing(cli, monkeypatch, target, size, write):
    info, rows, glossary = setup_target(monkeypatch, target, write)
    # ここでは用語集単体の再実行と配備先を検証する。
    dataset, columns, body = deploy.definition_for(target)
    header = {key: body[key] for key in ("displayName", "description")}
    monkeypatch.setattr(deploy, "definition_for", lambda target: (dataset, columns, header))
    assert len(rows) == size
    cli.side_effect = [response(info), response(rows), response([]), response(None), response([glossary])]
    deploy.main()
    commands = [call.args[0] for call in cli.call_args_list]
    assert len(commands) == (5 if write else 3)
    for command in commands:
        assert "--location=us-central1" in command
        flag = "--project_id" if command[0] == "bq" else "--project"
        assert f"{flag}=example-{target}" in command
    assert commands[2][3] == "list"
    if write:
        assert commands[3][3:5] == ["create", glossary["name"].split("/")[-1]]
        assert commands[4] == commands[2]


@pytest.mark.parametrize("value", ["", "invalid!", "example-ec"])
def test_project_rejected(cli, monkeypatch, value):
    setup_target(monkeypatch)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", value)
    monkeypatch.setenv("EC_PROJECT_ID", "example-ec")
    with pytest.raises(SystemExit):
        deploy.main()
    cli.assert_not_called()


@pytest.mark.parametrize("error", ["location", "dataset", "view", "missing", "extra", "name", "project"])
def test_wrong_dataset(cli, monkeypatch, error):
    info, rows, _ = setup_target(monkeypatch)
    if error == "location":
        info["location"] = "US"
    elif error == "dataset":
        info["datasetReference"]["datasetId"] = "other"
    elif error == "view":
        rows[0]["type"] = "VIEW"
    elif error == "missing":
        rows.pop()
    elif error == "extra":
        rows.append(rows[0])
    elif error == "name":
        rows[0]["tableReference"]["tableId"] = "other"
    else:
        rows[0]["tableReference"]["projectId"] = "example-ec"
    cli.side_effect = [response(info), response(rows)]
    with pytest.raises(SystemExit):
        deploy.main()
    assert cli.call_count <= 2


@pytest.mark.parametrize("mode", ["same", "drift", "wrong-project", "malformed", "failed", "invalid-json"])
def test_existing_or_unknown(cli, monkeypatch, mode):
    info, rows, glossary = setup_target(monkeypatch)
    if mode == "drift":
        glossary["description"] = "変更済み"
    if mode == "wrong-project":
        glossary["name"] = glossary["name"].replace("example-hub", "example-ec")
    result = response([glossary])
    if mode == "malformed":
        result = response({})
    elif mode == "failed":
        result = subprocess.CalledProcessError(1, ["gcloud"])
    elif mode == "invalid-json":
        result = subprocess.CompletedProcess([], 0, stdout="invalid")
    cli.side_effect = [response(info), response(rows), result]
    if mode == "same":
        deploy.main()
    else:
        with pytest.raises((SystemExit, subprocess.CalledProcessError, json.JSONDecodeError)):
            deploy.main()
    assert cli.call_count == 3


def test_numeric_project(cli, monkeypatch):
    info, rows, glossary = setup_target(monkeypatch)
    glossary["name"] = glossary["name"].replace("example-hub", "123")
    cli.side_effect = [response(info), response(rows), response([glossary]), response({"projectNumber": "123"})]
    deploy.main()
    assert cli.call_args.args[0][1:3] == ["projects", "describe"]


def test_verify_creation(cli, monkeypatch):
    info, rows, _ = setup_target(monkeypatch)
    cli.side_effect = [response(info), response(rows), response([]), response(None), response([])]
    with pytest.raises(SystemExit, match="作成後"):
        deploy.main()


@pytest.mark.parametrize("statement", ["CREATE SCHEMA", "CREATE TABLE"])
def test_ddl_scope(cli, monkeypatch, tmp_path, statement):
    setup_target(monkeypatch)
    source = next((deploy.DDL_DIR / "hub").glob("*.sql"))
    (tmp_path / "hub").mkdir()
    (tmp_path / "hub" / source.name).write_text(
        source.read_text().replace(statement + " `${PROJECT_ID}.", statement + " `other.")
    )
    monkeypatch.setattr(deploy, "DDL_DIR", tmp_path)
    with pytest.raises(SystemExit):
        deploy.main()
    cli.assert_not_called()
