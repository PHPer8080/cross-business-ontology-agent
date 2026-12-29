import logging
import os

from google.adk.plugins.bigquery_agent_analytics_plugin import (
    BigQueryAgentAnalyticsPlugin,
    BigQueryLoggerConfig,
    ToolResultClassification,
)
from google.auth.credentials import Credentials

logger = logging.getLogger(__name__)

DEFAULT_LOCATION = "us-central1"
DEFAULT_TABLE_ID = "agent_events"


def tool_metadata(content, event_type):
    if event_type in ("TOOL_STARTING", "TOOL_COMPLETED", "TOOL_ERROR"):
        name = content.get("tool")
        if name in (
            "transfer_to_agent",
            "list_skills",
            "load_skill",
            "load_skill_resource",
            "load_context_set",
            "ask_data_agent",
        ):
            return {"tool": name}
    return {}


def classify_result(*, result, **kwargs):
    if result in ("REJECTED", "FAILED"):
        return ToolResultClassification(status="ERROR", error_message=result)
    return ToolResultClassification(status="OK")


class ToolAnalyticsPlugin(BigQueryAgentAnalyticsPlugin):
    # ADK は分類器の前に再試行応答から error_message を作る。ログ用には区分だけを渡す。
    async def after_tool_callback(self, *, tool, tool_args, tool_context, result):
        from ..agents.data_analyst import skill_instructions
        from ..guards.data_agent_allowlist import ToolRejected, valid_tool_result

        outcome = "EXECUTED"
        if isinstance(result, ToolRejected):
            outcome = "REJECTED"
        elif not valid_tool_result(tool, tool_args, result, skill_instructions):
            outcome = "FAILED"
        await super().after_tool_callback(tool=tool, tool_args={}, tool_context=tool_context, result=outcome)

    async def on_tool_error_callback(self, *, tool, tool_args, tool_context, error):
        await super().on_tool_error_callback(
            tool=tool, tool_args={}, tool_context=tool_context, error=RuntimeError("FAILED")
        )


def env_bool(key: str, default: bool = False) -> bool:
    value = os.environ.get(key)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def build_bigquery_analytics_plugin(credentials: Credentials) -> BigQueryAgentAnalyticsPlugin | None:
    dataset_id = os.environ.get("AGENT_ANALYTICS_DATASET")
    if not dataset_id:
        logger.info("AGENT_ANALYTICS_DATASET が未設定のため、行動ログの BigQuery 記録は無効です。")
        return None

    project_id = os.environ["GOOGLE_CLOUD_PROJECT"]
    config = BigQueryLoggerConfig(
        table_id=os.environ.get("AGENT_ANALYTICS_TABLE", DEFAULT_TABLE_ID),
        exactly_once_delivery=env_bool("AGENT_ANALYTICS_EXACTLY_ONCE"),
        use_dedicated_background_loop=True,
        create_views=False,
        payload_column_denylist=["content_parts", "attributes"],
        content_formatter=tool_metadata,
        tool_result_classifier=classify_result,
        # LLM_RESPONSE とエラーイベントには本文とは別に error_message が残る。
        event_allowlist=[
            "INVOCATION_STARTING",
            "INVOCATION_COMPLETED",
            "AGENT_STARTING",
            "AGENT_COMPLETED",
            "LLM_REQUEST",
            "TOOL_STARTING",
            "TOOL_COMPLETED",
            "TOOL_ERROR",
        ],
    )

    logger.info("行動ログを BigQuery に記録します: %s.%s.%s", project_id, dataset_id, config.table_id)
    return ToolAnalyticsPlugin(
        project_id=project_id,
        dataset_id=dataset_id,
        location=os.environ.get("AGENT_ANALYTICS_LOCATION", DEFAULT_LOCATION),
        credentials=credentials,
        config=config,
    )
