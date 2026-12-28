import json
import os
import re
from typing import Any

from google.adk.tools import BaseTool, ToolContext
from google.adk.tools.data_agent.credentials import DATA_AGENT_TOKEN_CACHE_KEY

from data_agents.deploy import LOCATION, agent_id, resolve_definitions


def analysis_summary(definition):
    summary = json.loads(definition.read_text(encoding="utf-8"))["description"]
    if not summary.strip() or any(x in summary for x in ("projects/", "dataAgents/", "$", "\n", "|")):
        raise ValueError("Data Agent の業務概要が不正です")
    return summary


AGENT_SUMMARIES = {agent_id(path): analysis_summary(path) for path in resolve_definitions([])}
if not AGENT_SUMMARIES:
    raise ValueError("Data Agent の定義がありません。")
DATA_AGENT_SUMMARY = "\n".join(AGENT_SUMMARIES.values())


def confirmed_agents(deployed_names: tuple[str, ...], registry_names: tuple[str, ...]) -> dict[str, str]:
    hub = os.getenv("GOOGLE_CLOUD_PROJECT", "")
    expected = {
        f"projects/{hub}/locations/{LOCATION}/dataAgents/{name}": summary for name, summary in AGENT_SUMMARIES.items()
    }
    if not re.fullmatch("[a-z][a-z0-9-]{4,28}[a-z0-9]", hub) or any(
        sorted(names) != sorted(expected) for names in (deployed_names, registry_names)
    ):
        raise ValueError("許可済みの Data Agent と一致しません。")
    return expected


def build_data_agent_guard(allowed_names: tuple[str, ...]):
    def restrict_data_agent(tool: BaseTool, args: dict[str, Any], tool_context: ToolContext) -> dict | None:
        if tool.name != "ask_data_agent":
            return None
        if args.get("data_agent_name") not in allowed_names:
            return {"error": "指定された Data Agent は参照できません。"}
        # ADK は設定した ADC よりセッション内の資格情報を優先する。
        if DATA_AGENT_TOKEN_CACHE_KEY in tool_context.state:
            return {"error": "別の認証情報を含むセッションは利用できません。"}
        return None

    return restrict_data_agent
