from dataclasses import dataclass

import google.auth
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.llm_agent import LlmAgent
from google.adk.models.google_llm import Gemini
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.planners.built_in_planner import BuiltInPlanner
from google.adk.skills import Skill
from google.adk.tools.base_toolset import BaseToolset
from google.adk.tools.data_agent import DataAgentCredentialsConfig, DataAgentToolset
from google.adk.tools.data_agent.config import DataAgentToolConfig
from google.adk.tools.skill_toolset import SkillToolset
from google.genai import types

from ..guards import DATA_AGENT_SUMMARY, block_destructive_sql_intent, build_data_agent_guard, confirmed_name
from ..prompts import DATA_ANALYST_DESCRIPTION, DATA_ANALYST_SYSTEM_PROMPT, UNAVAILABLE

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


ANALYSIS_SKILL = "kurashi-works-analysis"


def build_skill_toolset(skill: Skill) -> SkillToolset:
    if skill.name != ANALYSIS_SKILL or not skill.instructions.strip() or skill.resources.scripts:
        raise ValueError("許可された分析 Skill を確認できません。")
    return SkillToolset(skills=[skill], tool_filter=["list_skills", "load_skill", "load_skill_resource"])


@dataclass(frozen=True)
class AnalysisTools:
    deployed_name: str
    registry_name: str
    skill: Skill
    context_reader: BaseToolset


def stop_unconfigured(callback_context: CallbackContext, llm_request: LlmRequest) -> LlmResponse:
    return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=UNAVAILABLE)]))


def build_data_analyst(connection: AnalysisTools | None = None) -> LlmAgent:
    tools = []
    name = None
    table = "利用できる接続先がありません。"
    if connection is not None:
        name = confirmed_name(connection.deployed_name, connection.registry_name)
        skill_toolset = build_skill_toolset(connection.skill)
        credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        data_toolset = DataAgentToolset(
            tool_filter=["ask_data_agent"],
            credentials_config=DataAgentCredentialsConfig(credentials=credentials),
            data_agent_tool_config=DataAgentToolConfig(max_query_result_rows=500),
        )
        tools = [skill_toolset, connection.context_reader, data_toolset]
        table = f"| リソース名 | 対象 |\n|---|---|\n| `{name}` | {DATA_AGENT_SUMMARY} |"

    return LlmAgent(
        model=Gemini(model="gemini-3.5-flash", retry_options=RETRY_OPTIONS),
        name="data_analyst",
        description=DATA_ANALYST_DESCRIPTION,
        instruction=DATA_ANALYST_SYSTEM_PROMPT.format(DATA_AGENT_TABLE=table),
        tools=tools,
        before_tool_callback=[block_destructive_sql_intent, build_data_agent_guard(name)],
        before_model_callback=stop_unconfigured if connection is None else None,
        planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MEDIUM)),
        generate_content_config=types.GenerateContentConfig(safety_settings=SAFETY_SETTINGS),
    )


# Registry と MCP の接続確認が揃うまでは旧 EC の定義を読み込まない。
data_analyst_agent = build_data_analyst()
