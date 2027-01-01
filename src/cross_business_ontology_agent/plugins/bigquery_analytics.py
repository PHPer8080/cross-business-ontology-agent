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


def classify_result(*, result, **kwargs):
    if result in ("REJECTED", "FAILED"):
        return ToolResultClassification(status="ERROR", error_message=result)
    return ToolResultClassification(status="OK")


class ToolAnalyticsPlugin(BigQueryAgentAnalyticsPlugin):
    def __init__(self, *, skill_instructions: dict[str, str], **kwargs) -> None:
        super().__init__(**kwargs)
        self.skill_instructions = skill_instructions

    # guards.root -> plugins -> guards.data_agent_allowlist の循環 import を避ける。
    # ADK は分類器の前に再試行応答から error_message を作る。ログ用には区分だけを渡す。
    async def after_tool_callback(self, *, tool, tool_args, tool_context, result):
        try:
            from ..guards.data_agent_allowlist import ToolRejected, valid_tool_result

            outcome = "EXECUTED"
            if isinstance(result, ToolRejected):
                outcome = "REJECTED"
            elif not valid_tool_result(tool, tool_args, result, self.skill_instructions):
                outcome = "FAILED"
        except Exception:
            logger.warning("ツール結果の分類に失敗しました (%s)", type(tool).__name__)
            outcome = "FAILED"
        await super().after_tool_callback(tool=tool, tool_args={}, tool_context=tool_context, result=outcome)

    async def on_tool_error_callback(self, *, tool, tool_args, tool_context, error):
        await super().on_tool_error_callback(
            tool=tool, tool_args={}, tool_context=tool_context, error=RuntimeError("FAILED")
        )


def build_bigquery_analytics_plugin(
    credentials: Credentials,
    skill_instructions: dict[str, str],
    tool_names: frozenset[str],
) -> BigQueryAgentAnalyticsPlugin | None:
    dataset_id = os.environ.get("AGENT_ANALYTICS_DATASET")
    if not dataset_id:
        logger.info("AGENT_ANALYTICS_DATASET が未設定のため、行動ログの BigQuery 記録は無効です。")
        return None

    def tool_metadata(content, event_type):
        if event_type in ("TOOL_STARTING", "TOOL_COMPLETED", "TOOL_ERROR") and isinstance(content, dict):
            name = content.get("tool")
            if name in tool_names:
                return {"tool": name}
        return {}

    project_id = os.environ["GOOGLE_CLOUD_PROJECT"]
    config = BigQueryLoggerConfig(
        table_id=os.environ.get("AGENT_ANALYTICS_TABLE", DEFAULT_TABLE_ID),
        exactly_once_delivery=os.environ.get("AGENT_ANALYTICS_EXACTLY_ONCE", "").strip().lower()
        in ("1", "true", "yes", "on"),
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
        skill_instructions=skill_instructions,
        project_id=project_id,
        dataset_id=dataset_id,
        location=os.environ.get("AGENT_ANALYTICS_LOCATION", DEFAULT_LOCATION),
        credentials=credentials,
        config=config,
    )
