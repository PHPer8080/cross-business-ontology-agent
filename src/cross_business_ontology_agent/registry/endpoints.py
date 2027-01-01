import json
import os
import re
from string import Template

from google.auth.credentials import Credentials
from google.auth.transport.requests import AuthorizedSession

from data_agents.deploy import LOCATION

from ..guards.data_agent_allowlist import AGENT_DEFINITIONS, AGENT_SUMMARIES

REGISTRY = "https://agentregistry.googleapis.com/v1"
DATA_ANALYTICS = "https://geminidataanalytics.googleapis.com/v1"
CATALOG_MCP = "https://dataplex.googleapis.com/mcp"


def read_json(response) -> dict:
    response.raise_for_status()
    if response.status_code != 200 or not isinstance(body := response.json(), dict) or "error" in body:
        raise ValueError("接続先の応答が不正です。")
    return body


def get_json(session: AuthorizedSession, url: str, **params) -> dict:
    return read_json(session.get(url, params=params, timeout=20, allow_redirects=False))


def check_lookup(tools: list[dict]) -> None:
    (lookup,) = (tool for tool in tools if tool["name"] == "lookup_entry")
    hints = lookup["annotations"]
    if hints["readOnlyHint"] is not True or hints.get("destructiveHint"):
        raise ValueError("読み取り専用の lookup_entry を確認できません。")


def catalog_request(session: AuthorizedSession, hub: str, method: str, params: dict) -> dict:
    response = session.post(
        CATALOG_MCP,
        headers={"x-goog-user-project": hub, "Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        timeout=20,
        allow_redirects=False,
    )
    body = read_json(response)
    if body["jsonrpc"] != "2.0" or body["id"] != 1 or body["result"].get("isError"):
        raise ValueError("Knowledge Catalog MCP の応答が不正です。")
    return body["result"]


def catalog_endpoint(session: AuthorizedSession, hub: str, parent: str) -> None:
    project = get_json(session, f"https://cloudresourcemanager.googleapis.com/v3/projects/{hub}")
    if project["projectId"] != hub or not re.fullmatch(r"projects/[0-9]+", project["name"]):
        raise ValueError("ハブのプロジェクト番号を確認できません。")
    number = project["name"].split("/")[1]
    server_id = f"urn:mcp:googleapis.com:projects:{number}:locations:{LOCATION}:dataplex"
    page = get_json(session, f"{REGISTRY}/{parent}/mcpServers", filter=f'mcp_server_id = "{server_id}"')
    (server,) = page["mcpServers"]
    (interface,) = (i for i in server["interfaces"] if i["url"] == CATALOG_MCP)
    if (
        page.get("nextPageToken")
        or page.get("unreachable")
        or server["mcpServerId"] != server_id
        or not re.fullmatch(f"{parent}/mcpServers/[^/]+", server["name"])
        or interface["protocolBinding"] != "JSONRPC"
    ):
        raise ValueError("Knowledge Catalog MCP の登録が一致しません。")
    check_lookup(server["tools"])

    tools, cursors = [], set()
    params = {}
    while True:
        result = catalog_request(session, hub, "tools/list", params)
        tools.extend(result["tools"])
        cursor = result.get("nextCursor")
        if cursor is None or cursor == "":
            break
        if not isinstance(cursor, str) or cursor in cursors:
            raise ValueError("MCP の次ページの指定が不正です。")
        cursors.add(cursor)
        params = {"cursor": cursor}
    check_lookup(tools)


def registry_endpoints(credentials: Credentials) -> tuple[dict[str, str], dict[str, tuple[str, ...]]]:
    hub = os.environ["GOOGLE_CLOUD_PROJECT"]
    spokes = {key: os.environ[key] for key in ("EC_PROJECT_ID", "MOVING_PROJECT_ID")}
    projects = {hub, *spokes.values()}
    if len(projects) != 3 or not all(re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", p) for p in projects):
        raise ValueError("ハブと各事業のプロジェクトを確認できません。")
    parent = f"projects/{hub}/locations/{LOCATION}"
    with AuthorizedSession(credentials) as session:
        targets = {}
        agents = {}
        for identifier, body in AGENT_DEFINITIONS.items():
            service_name = f"{parent}/services/{identifier}"
            service = get_json(session, f"{REGISTRY}/{service_name}")
            name = f"{parent}/dataAgents/{identifier}"
            url = f"{DATA_ANALYTICS}/{name}"
            interfaces = [{"url": url, "protocolBinding": "HTTP_JSON"}]
            if service["name"] != service_name or service["interfaces"] != interfaces:
                raise ValueError("Data Agent の登録と接続先が一致しません。")

            data = get_json(session, url)
            definition = json.loads(Template(body).substitute(spokes))
            published = data["dataAnalyticsAgent"]["publishedContext"]
            expected = definition["dataAnalyticsAgent"]["publishedContext"]
            published_options = published.get("options")
            expected_options = expected.get("options")
            if not isinstance(published_options, dict) or not isinstance(expected_options, dict):
                raise ValueError("Data Agent の公開設定が定義と一致しません。")
            # 未指定の model も API は既定値を補って返す。
            if "model" in published_options:
                expected_options.setdefault("model", "MODEL_UNSPECIFIED")
            if data["name"] != name or published != expected:
                raise ValueError("Data Agent の公開設定が定義と一致しません。")
            bq = published["datasourceReferences"]["bq"]
            tables = {ref["projectId"] for ref in bq["tableReferences"]}
            graphs = {ref["projectId"] for ref in bq["propertyGraphReferences"]}
            if not tables or not graphs <= tables <= set(spokes.values()):
                raise ValueError("Data Agent の参照事業が不正です。")
            agents[name] = AGENT_SUMMARIES[identifier]
            targets[name] = tuple(t for t in ("MOVING", "EC") if spokes[f"{t}_PROJECT_ID"] in tables)
        catalog_endpoint(session, hub, parent)
        return agents, targets
