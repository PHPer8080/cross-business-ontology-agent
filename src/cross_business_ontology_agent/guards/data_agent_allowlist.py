import json
import re
import unicodedata
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.tools import BaseTool, ToolContext
from google.adk.tools.data_agent.credentials import DATA_AGENT_TOKEN_CACHE_KEY
from google.genai import types

from data_agents.deploy import agent_id, resolve_definitions

from ..prompts import UNAVAILABLE


def analysis_summary(definition):
    summary = json.loads(definition)["description"]
    if not summary.strip() or any(x in summary for x in ("projects/", "dataAgents/", "$", "\n", "|")):
        raise ValueError("Data Agent の業務概要が不正です")
    return summary


AGENT_DEFINITIONS = {agent_id(path): path.read_text(encoding="utf-8") for path in resolve_definitions([])}
if not AGENT_DEFINITIONS:
    raise ValueError("Data Agent の定義がありません。")
AGENT_SUMMARIES = {key: analysis_summary(body) for key, body in AGENT_DEFINITIONS.items()}
DATA_AGENT_SUMMARY = "\n".join(AGENT_SUMMARIES.values())


# ADK は事前ガードの返答も事後ガードに渡す。外部の取得結果と型で区別する。
class ToolRejected(dict):
    pass


class MissingPrerequisite(ToolRejected):
    pass


def next_data_tool(context: CallbackContext) -> str | None:
    if context.state.get("temp:analysis_skill") != context.invocation_id:
        return None
    loaded = context.state.get("temp:context_set")
    if not loaded or loaded[0] != context.invocation_id:
        return "load_context_set"
    return "ask_data_agent" if loaded[2] else None


def build_analysis_request_guard():
    def limit_tools(callback_context: CallbackContext, llm_request: LlmRequest) -> None:
        # 前ターンの履歴にツール名が残るため、宣言を絞っても実行時の検査は必要。
        hidden = {"load_context_set", "ask_data_agent"} - {next_data_tool(callback_context)}
        for tool in llm_request.config.tools or []:
            if isinstance(tool, types.Tool) and tool.function_declarations:
                tool.function_declarations = [d for d in tool.function_declarations if d.name not in hidden]

    return limit_tools


# 地域別集計と区別し、識別子を照合キーに指定した依頼を送信前に止める。
IDENTIFIER = r"(?:電話番号|氏名|同姓同名|住所|事業別id|ローカルid|(?<!共通)会員id|顧客id|phone|address|full_name)"
IDENTITY_MATCH = re.compile(
    rf"{IDENTIFIER}(?:"
    rf"\s*=\s*[\w.]*{IDENTIFIER}"
    r"|(?:が[^。、\nが]+と|[をでがのと])?(?:一致|同じ|照合|名寄せ|突合|紐[づ付]け|結合|キーに|join)"
    r"(?!せず|しない|させず|禁止|ない))"
)


def build_data_agent_guard(targets: dict[str, tuple[str, ...]]):
    def restrict_data_agent(tool: BaseTool, args: dict[str, Any], tool_context: ToolContext) -> dict | None:
        if tool_context.state.get("temp:analysis_failed") == tool_context.invocation_id:
            return ToolRejected(error=UNAVAILABLE)
        if tool.name not in ("load_context_set", "ask_data_agent"):
            return None
        name = args.get("data_agent_name")
        if not isinstance(name, str) or name not in targets:
            return ToolRejected(error="指定された Data Agent は参照できません。")
        # ADK は設定した ADC よりセッション内の資格情報を優先する。
        if DATA_AGENT_TOKEN_CACHE_KEY in tool_context.state:
            return ToolRejected(error="別の認証情報を含むセッションは利用できません。")
        if tool_context.state.get("temp:analysis_skill") != tool_context.invocation_id:
            return MissingPrerequisite(next_step="このターンの分析スキルを load_skill で読んでください。")
        context = tool_context.state.get("temp:context_set")
        if context and context[0] == tool_context.invocation_id and context[1] != name:
            return MissingPrerequisite(next_step="このターンでは最初に選んだ Data Agent だけを使ってください。")
        if tool.name == "load_context_set":
            return None if set(args) == {"data_agent_name"} else ToolRejected(error=UNAVAILABLE)
        if next_data_tool(tool_context) != "ask_data_agent":
            return MissingPrerequisite(
                next_step="このターンで同じ宛先の load_context_set を実行してから ask_data_agent を呼んでください。"
            )
        if set(args) != {"data_agent_name", "query"} or context[2] in args["query"] or "## 業務規則" in args["query"]:
            return ToolRejected(error="問いだけを指定してください。")
        if len(targets[name]) > 1 and IDENTITY_MATCH.search(unicodedata.normalize("NFKC", args["query"]).lower()):
            return MissingPrerequisite(
                next_step="事業間の人物同定には正式な対応関係だけを使い、なければ算出不能としてください。"
            )
        # モデルに本文を転記させず、照合済みの固定順を維持する。
        args["query"] += "\n\n## 業務規則\n\n" + context[2]
        return None

    return restrict_data_agent


def has_analysis_result(messages: Any) -> bool:
    # ADK の SUCCESS はストリーム取得の成功。途中のエラーは後続の再照会で回復し得る。
    if not isinstance(messages, list):
        return False
    for message in reversed(messages):
        if not isinstance(message, dict) or "error" in message:
            return False
        data = message.get("Data Retrieved")
        if isinstance(data, dict) and isinstance(data.get("rows"), list):
            return True
        text = message.get("text")
        if isinstance(text, dict) and text.get("textType") == "FINAL_RESPONSE":
            parts = text.get("parts")
            if isinstance(parts, list) and any(isinstance(part, str) and part.strip() for part in parts):
                return True
    return False


def valid_tool_result(tool, args, tool_response, instructions):
    # list_skills は辞書ではなくカタログの文字列を返す。
    if tool.name not in ("load_skill", "load_skill_resource", "load_context_set", "ask_data_agent"):
        return True
    result = tool_response if isinstance(tool_response, dict) else {}
    valid = bool(result) and not result.get("error") and result.get("status") != "ERROR"
    if tool.name == "ask_data_agent":
        valid = valid and result.get("status") == "SUCCESS" and has_analysis_result(result.get("response"))
    elif tool.name == "load_skill":
        name = args.get("skill_name")
        valid = (
            valid
            and name in instructions
            and result.get("skill_name") == name
            and (result.get("instructions") == instructions[name])
        )
    return valid


def build_analysis_result_guard(instructions: dict[str, str]):
    def check_result(
        tool: BaseTool, args: dict[str, Any], tool_context: ToolContext, tool_response: Any
    ) -> dict | None:
        if isinstance(tool_response, MissingPrerequisite):
            return None
        if valid_tool_result(tool, args, tool_response, instructions):
            if tool.name == "load_skill" and args["skill_name"] != "response-format":
                tool_context.state["temp:analysis_skill"] = tool_context.invocation_id
            return None
        tool_context.state["temp:context_set"] = None
        tool_context.state["temp:analysis_failed"] = tool_context.invocation_id
        return {"error": UNAVAILABLE}

    return check_result
