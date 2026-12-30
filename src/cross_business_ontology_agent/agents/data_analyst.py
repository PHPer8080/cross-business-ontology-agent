import logging
import os
from urllib.parse import urlparse
from zipfile import BadZipFile

import google.auth
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.llm_agent import LlmAgent
from google.adk.models.google_llm import Gemini
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.models.registry import LLMRegistry
from google.adk.planners.built_in_planner import BuiltInPlanner
from google.adk.tools.data_agent import DataAgentCredentialsConfig, DataAgentToolset
from google.adk.tools.data_agent.config import DataAgentToolConfig
from google.adk.tools.skill_toolset import SkillLifecycleConfig, SkillLifecycleMode, SkillToolset
from google.auth import impersonated_credentials
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.genai import types
from google.oauth2.credentials import Credentials as UserCredentials
from pydantic import Field
from requests import RequestException

from ..context_set import build_context_reader
from ..guards import block_destructive_sql_intent, build_analysis_result_guard, build_data_agent_guard
from ..prompts import DATA_ANALYST_DESCRIPTION, DATA_ANALYST_SYSTEM_PROMPT, UNAVAILABLE
from ..registry_endpoints import registry_endpoints
from ..registry_skills import registry_skills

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


ANALYST_MODE = os.getenv("ANALYST_MODE")
SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


def analyst_credentials():
    for key in ("GOOGLE_CLOUD_PROJECT", "EC_PROJECT_ID", "MOVING_PROJECT_ID"):
        if not os.getenv(key):
            raise ValueError(f"{key} を .env または環境変数に設定してください。")

    hub = os.environ["GOOGLE_CLOUD_PROJECT"]
    expected = f"{os.environ['ANALYST_SERVICE_ACCOUNT_ID']}@{hub}.iam.gserviceaccount.com"
    adc, _ = google.auth.default(scopes=SCOPES)
    if isinstance(adc, UserCredentials) and ANALYST_MODE in ("web", "eval"):
        # ADK の GCS 保存処理はアプリの認証を受け取らず、ADC を直接使う。
        if ANALYST_MODE == "eval" and urlparse(os.getenv("ADK_EVAL_STORAGE_URI", "")).scheme == "gs":
            raise ValueError("GCS への直接保存には分析用 SA の ADC が必要です。ローカル保存も選べます。")
        adc = impersonated_credentials.Credentials(adc, expected, SCOPES)
    if getattr(adc, "service_account_email", None) != expected:
        raise ValueError("ADC の実行主体がハブの分析用サービスアカウントと一致しません。")
    if ANALYST_MODE == "eval":
        # 偽装権限はトークンの初回取得まで検査されない。
        adc.refresh(Request())
    return adc


try:
    credentials = analyst_credentials()
except (GoogleAuthError, OSError, ValueError) as exc:
    if ANALYST_MODE != "eval":
        raise
    reason = str(exc) if type(exc) is ValueError else f"ADC・偽装権限・通信を確認してください ({type(exc).__name__})"
    logging.getLogger(__name__).error("評価の起動に失敗しました。%s", reason)
    # ADK の採点不合格（終了コード 1）と区別し、残りのセットも停止する。
    raise SystemExit(2) from None


# 無応答ソケットによる評価ハングを防ぐ（google-genai の timeout はミリ秒指定）。
MODEL_TIMEOUT_MS = 180_000


class AnalystGemini(Gemini):
    client_kwargs: dict = Field(
        default_factory=lambda: {
            "credentials": credentials,
            "http_options": types.HttpOptions(timeout=MODEL_TIMEOUT_MS),
        },
        exclude=True,
        repr=False,
    )


if ANALYST_MODE == "eval":
    # 採点者とユーザー役は Root とは別にモデル名から生成される。
    LLMRegistry.register(AnalystGemini)


def analysis_tools():
    if not os.getenv("SKILL_REVISIONS"):
        return [], {}, {}
    skills = SkillToolset(
        skills=registry_skills(credentials),
        tool_filter=SKILL_TOOLS,
        lifecycle_config=SkillLifecycleConfig(default_mode=SkillLifecycleMode.EPHEMERAL),
    )
    agents, mcp_url, targets = registry_endpoints(credentials)
    reader = build_context_reader(mcp_url, credentials, targets)
    data_toolset = DataAgentToolset(
        tool_filter=["ask_data_agent"],
        credentials_config=DataAgentCredentialsConfig(credentials=credentials),
        data_agent_tool_config=DataAgentToolConfig(max_query_result_rows=500),
    )
    return [skills, reader, data_toolset], agents, targets


def build_data_analyst() -> tuple[LlmAgent, dict[str, str]]:
    try:
        tools, agents, targets = analysis_tools()
    except (GoogleAuthError, RequestException, KeyError, ValueError, TypeError, BadZipFile, AttributeError) as exc:
        logging.getLogger(__name__).error("分析 Skill または接続先の照合に失敗しました (%s)", type(exc).__name__)
        tools, agents, targets = [], {}, {}
    table = "利用できる接続先がありません。"
    if agents:
        table = "| リソース名 | 対象 |\n|---|---|\n" + "\n".join(
            f"| `{name}` | {summary} |" for name, summary in agents.items()
        )

    instructions = {s.name: s.instructions for s in tools[0].skills} if tools else {}
    agent = LlmAgent(
        model=AnalystGemini(model="gemini-3.8-flash", retry_options=RETRY_OPTIONS),
        name="data_analyst",
        description=DATA_ANALYST_DESCRIPTION,
        instruction=DATA_ANALYST_SYSTEM_PROMPT.format(DATA_AGENT_TABLE=table),
        tools=tools,
        before_tool_callback=[block_destructive_sql_intent, build_data_agent_guard(targets)],
        after_tool_callback=build_analysis_result_guard(instructions) if tools else None,
        before_model_callback=stop_after_failure if tools else stop_unconfigured,
        planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MEDIUM)),
        generate_content_config=types.GenerateContentConfig(safety_settings=SAFETY_SETTINGS),
    )
    return agent, instructions


data_analyst_agent, skill_instructions = build_data_analyst()
