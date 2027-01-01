import asyncio
import logging
import os

from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.invocation_context import InvocationContext
from google.adk.agents.run_config import StreamingMode
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.auth.credentials import Credentials
from google.auth.transport.requests import AuthorizedSession
from google.genai import types

logger = logging.getLogger(__name__)

DEFAULT_LOCATION = "us-central1"
# 初回はコールドスタートで 10 秒程度かかる (2 回目以降は 1 秒未満)
TIMEOUT_SECONDS = 30

BLOCKED_MESSAGE = "安全性チェックによりブロックされました。内容を変えて再度お試しください。"
UNAVAILABLE_MESSAGE = "安全性チェックを実行できなかったため、処理を中断しました。時間をおいて再度お試しください。"


def text_response(text: str) -> LlmResponse:
    return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=text)]))


def visible_text(content: types.Content | None) -> str:
    if not content:
        return ""
    return "".join(part.text for part in content.parts or [] if part.text and not part.thought)


class ModelArmorPlugin(BasePlugin):
    def __init__(self, *, credentials: Credentials, template_id: str, fail_closed: bool = True) -> None:
        super().__init__(name="model_armor")
        project_id = os.environ["GOOGLE_CLOUD_PROJECT"]
        location = os.environ.get("MODEL_ARMOR_LOCATION", DEFAULT_LOCATION)
        self.credentials = credentials
        self.fail_closed = fail_closed
        self.url = (
            f"https://modelarmor.{location}.rep.googleapis.com/v1"
            f"/projects/{project_id}/locations/{location}/templates/{template_id}"
        )

    def check(self, method: str, key: str, text: str) -> LlmResponse | None:
        try:
            with AuthorizedSession(self.credentials) as session:
                response = session.post(
                    f"{self.url}:{method}",
                    json={key: {"text": text}},
                    timeout=TIMEOUT_SECONDS,
                    allow_redirects=False,
                )
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError("Model Armor の応答が不正です")
            result = response.json()["sanitizationResult"]
            # SDP は他のフィルタと判定の階層が異なるため、総合判定を使う。
            if result["filterMatchState"] == "MATCH_FOUND":
                return text_response(BLOCKED_MESSAGE)
            if result["filterMatchState"] != "NO_MATCH_FOUND" or result["invocationResult"] != "SUCCESS":
                raise ValueError("Model Armor の検査が完了していません")
        except Exception:
            logger.exception("Model Armor %s の呼び出しに失敗しました", method)
            return text_response(UNAVAILABLE_MESSAGE) if self.fail_closed else None
        return None

    async def before_run_callback(self, *, invocation_context: InvocationContext) -> None:
        # 検査前の断片が利用者に届かないよう、モデルからは応答全体を受け取る。
        config = invocation_context.run_config
        if config and config.streaming_mode == StreamingMode.SSE:
            invocation_context.run_config = config.model_copy(update={"streaming_mode": StreamingMode.NONE})

    async def before_model_callback(
        self, *, callback_context: CallbackContext, llm_request: LlmRequest
    ) -> LlmResponse | None:
        text = visible_text(callback_context.user_content)
        return await asyncio.to_thread(self.check, "sanitizeUserPrompt", "userPromptData", text) if text else None

    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: LlmResponse
    ) -> LlmResponse | None:
        if llm_response.partial:
            return None
        text = visible_text(llm_response.content)
        return await asyncio.to_thread(self.check, "sanitizeModelResponse", "modelResponseData", text) if text else None


def build_model_armor_plugin(credentials: Credentials) -> ModelArmorPlugin | None:
    template_id = os.environ.get("MODEL_ARMOR_TEMPLATE")
    if not template_id:
        logger.info("MODEL_ARMOR_TEMPLATE が未設定のため、Model Armor による検査は無効です")
        return None
    fail_closed = os.environ.get("MODEL_ARMOR_FAIL_CLOSED", "true").strip().lower() != "false"
    return ModelArmorPlugin(credentials=credentials, template_id=template_id, fail_closed=fail_closed)
