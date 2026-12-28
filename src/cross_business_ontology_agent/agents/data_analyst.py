import logging
import os
from zipfile import BadZipFile

import google.auth
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.llm_agent import LlmAgent
from google.adk.models.google_llm import Gemini
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.planners.built_in_planner import BuiltInPlanner
from google.adk.tools.data_agent import DataAgentCredentialsConfig, DataAgentToolset
from google.adk.tools.data_agent.config import DataAgentToolConfig
from google.adk.tools.skill_toolset import SkillToolset
from google.auth.exceptions import GoogleAuthError
from google.genai import types
from requests import RequestException

from ..guards import block_destructive_sql_intent, build_analysis_result_guard, build_data_agent_guard
from ..prompts import DATA_ANALYST_DESCRIPTION, DATA_ANALYST_SYSTEM_PROMPT, UNAVAILABLE
from .context_set import build_context_reader
from .registry_endpoints import registry_endpoints
from .registry_skills import registry_skills

SKILL_TOOLS = ["list_skills", "load_skill", "load_skill_resource"]

# Gemini は動的共有クォータで運用されており 429 が一時的に返る。
# コンソールから上限を引き上げられないため指数バックオフで吸収する
RETRY_OPTIONS = types.HttpRetryOptions(
    attempts=5, initial_delay=2, max_delay=60, exp_base=2, http_status_codes=[429, 503]
)

# Gemini 組み込みのコンテンツフィルタを既定任せにせず明示する
SAFETY_SETTINGS = [
    types.SafetySetting(category=category, threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE)
    for category in (
        types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
        types.HarmCategory.HARM_CATEGORY_HARASSMENT,
        types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
        types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
    )
]


def stop_unconfigured(callback_context: CallbackContext, llm_request: LlmRequest) -> LlmResponse:
    return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=UNAVAILABLE)]))


def stop_after_failure(callback_context: CallbackContext, llm_request: LlmRequest) -> LlmResponse | None:
    if callback_context.state.get("temp:analysis_failed") == callback_context.invocation_id:
        return stop_unconfigured(callback_context, llm_request)
    return None


def stop_without_data(callback_context: CallbackContext, llm_response: LlmResponse) -> LlmResponse:
    # Skill の確認だけで業務上の回答を生成させない。
    if llm_response.content:
        calls = [p for p in llm_response.content.parts or [] if p.function_call and p.function_call.name in SKILL_TOOLS]
        if calls:
            return llm_response.model_copy(update={"content": types.Content(role="model", parts=calls)})
    return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=UNAVAILABLE)]))


credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
expected = os.getenv("ANALYST_SERVICE_ACCOUNT")
if not expected or getattr(credentials, "service_account_email", None) != expected:
    raise ValueError("分析用サービスアカウントの ADC を設定してください。")


def analysis_tools():
    if not os.getenv("GOOGLE_CLOUD_PROJECT") or not os.getenv("SKILL_REVISIONS"):
        return [], {}
    skills = SkillToolset(skills=registry_skills(credentials), tool_filter=SKILL_TOOLS)
    if not (os.getenv("EC_PROJECT_ID") or os.getenv("MOVING_PROJECT_ID")):
        return [skills], {}

    agents, mcp_url, targets = registry_endpoints(credentials)
    reader = build_context_reader(mcp_url, credentials, targets)
    data_toolset = DataAgentToolset(
        tool_filter=["ask_data_agent"],
        credentials_config=DataAgentCredentialsConfig(credentials=credentials),
        data_agent_tool_config=DataAgentToolConfig(max_query_result_rows=500),
    )
    return [skills, reader, data_toolset], agents


def build_data_analyst() -> LlmAgent:
    try:
        tools, agents = analysis_tools()
    except (GoogleAuthError, RequestException, KeyError, ValueError, TypeError, BadZipFile, AttributeError) as exc:
        logging.getLogger(__name__).error("分析 Skill または接続先の照合に失敗しました (%s)", type(exc).__name__)
        tools, agents = [], {}
    table = "利用できる接続先がありません。"
    if agents:
        table = "| リソース名 | 対象 |\n|---|---|\n" + "\n".join(
            f"| `{name}` | {summary} |" for name, summary in agents.items()
        )

    instructions = {s.name: s.instructions for s in tools[0].skills} if tools else {}
    return LlmAgent(
        model=Gemini(model="gemini-3.5-flash", retry_options=RETRY_OPTIONS),
        name="data_analyst",
        description=DATA_ANALYST_DESCRIPTION,
        instruction=DATA_ANALYST_SYSTEM_PROMPT.format(DATA_AGENT_TABLE=table),
        tools=tools,
        before_tool_callback=[block_destructive_sql_intent, build_data_agent_guard(tuple(agents))],
        after_tool_callback=build_analysis_result_guard(instructions) if tools else None,
        before_model_callback=stop_after_failure if tools else stop_unconfigured,
        after_model_callback=stop_without_data if tools and not agents else None,
        planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MEDIUM)),
        generate_content_config=types.GenerateContentConfig(safety_settings=SAFETY_SETTINGS),
    )


data_analyst_agent = build_data_analyst()
