import asyncio
import json
import os
import re
from hashlib import sha256

from google.adk.tools import FunctionTool, ToolContext
from google.auth.credentials import Credentials
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from requests import RequestException

from .prompts import UNAVAILABLE
from .registry_endpoints import catalog_request

LOCATION = "us-central1"
PAGES = ("agents", "documents", "documents/business-rules")
OVERVIEW = "projects/dataplex-types/locations/global/aspectTypes/overview"


def read_page(session: AuthorizedSession, url: str, hub: str, entry: str) -> str:
    arguments = dict(projectId=hub, location=LOCATION, entry=entry, view="CUSTOM", aspectTypes=[OVERVIEW])
    result = catalog_request(session, url, hub, "tools/call", {"name": "lookup_entry", "arguments": arguments})
    page = result["structuredContent"]["entry"]
    ((key, aspect),) = page["aspects"].items()
    # API はシステムアスペクトのプロジェクトを番号で返す。
    project = aspect["aspectType"].split("/")[1]
    if (
        page["name"] != entry
        or not (project.isdecimal() or project == "dataplex-types")
        or aspect["aspectType"] != OVERVIEW.replace("dataplex-types", project)
        or key != f"{project}.global.overview"
        or aspect["data"]["contentType"] != "MARKDOWN"
    ):
        raise ValueError("Context Set のページが一致しません。")
    markdown = aspect["data"]["content"].replace("\r\n", "\n").replace("\r", "\n")
    body = markdown.partition("\n## OKF Metadata")[0].strip()
    if not body or body.splitlines()[0] != "# " + page["entrySource"]["displayName"]:
        raise ValueError("Context Set の見出しが一致しません。")
    return body


def build_context_reader(url: str, credentials: Credentials, targets: dict[str, tuple[str, ...]]) -> FunctionTool:
    hub = os.environ["GOOGLE_CLOUD_PROJECT"]
    groups = {}
    for target in ("MOVING", "EC"):
        project = os.environ[f"{target}_PROJECT_ID"]
        group = os.environ[f"{target}_CONTEXT_SET"]
        digest = os.environ[f"{target}_CONTEXT_SHA256"]
        if not re.fullmatch(r"[a-z][a-z0-9-]+", group) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Context Set の ID または照合値が不正です。")
        groups[target] = (project, group, digest)

    def fetch(data_agent_name: str) -> str:
        bodies = []
        with AuthorizedSession(credentials) as session:
            for target in targets[data_agent_name]:
                project, group, digest = groups[target]
                prefix = f"projects/{project}/locations/{LOCATION}/entryGroups/{group}/entries"
                rows = []
                for page in PAGES:
                    text = read_page(session, url, hub, f"{prefix}/{page}")
                    rows.append([group, page, sha256(text.encode()).hexdigest()])
                    bodies.append(text)
                if sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest() != digest:
                    raise ValueError("Context Set の本文または順序が一致しません。")
        return "\n\n".join(bodies)

    async def load_context_set(data_agent_name: str, tool_context: ToolContext) -> dict:
        if data_agent_name not in targets:
            return {"error": UNAVAILABLE}
        # 並列呼び出しでも取得開始時点で宛先を固定し、検証完了まで照会を許可しない。
        tool_context.state["temp:context_set"] = (tool_context.invocation_id, data_agent_name, None)
        try:
            body = await asyncio.to_thread(fetch, data_agent_name)
        except (GoogleAuthError, RequestException, KeyError, IndexError, ValueError, TypeError, AttributeError):
            return {"error": UNAVAILABLE}
        tool_context.state["temp:context_set"] = (tool_context.invocation_id, data_agent_name, body)
        return {"context": body}

    return FunctionTool(func=load_context_set)
