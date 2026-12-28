import re
from typing import Any

from google.adk.tools import BaseTool, ToolContext
from google.adk.tools.data_agent.credentials import DATA_AGENT_TOKEN_CACHE_KEY

DATA_AGENT_SUMMARY = "引越しの見積・契約・作業割当と家電 EC の注文・出荷・返品。両事業の比較も対象。"
RESOURCE_NAME = re.compile(r"projects/[a-z0-9-]+/locations/[a-z0-9-]+/dataAgents/[A-Za-z0-9_-]+")


def confirmed_name(deployed_name: str, registry_name: str) -> str:
    # Registry の検索結果で配備定義の許可範囲を広げない。
    if deployed_name != registry_name or not RESOURCE_NAME.fullmatch(deployed_name):
        raise ValueError("許可済みの Data Agent と一致しません。")
    return deployed_name


def build_data_agent_guard(allowed_name: str | None):
    def restrict_data_agent(tool: BaseTool, args: dict[str, Any], tool_context: ToolContext) -> dict | None:
        if tool.name != "ask_data_agent":
            return None
        if not allowed_name or args.get("data_agent_name") != allowed_name:
            return {"error": "指定された Data Agent は参照できません。"}
        # ADK は設定した ADC よりセッション内の資格情報を優先する。
        if DATA_AGENT_TOKEN_CACHE_KEY in tool_context.state:
            return {"error": "別の認証情報を含むセッションは利用できません。"}
        return None

    return restrict_data_agent
