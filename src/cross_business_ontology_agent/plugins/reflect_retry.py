import logging

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins import ReflectAndRetryModelPlugin
from google.genai import types

from .model_armor import text_response

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
NO_USABLE_PART = "NO_USABLE_PART"
FALLBACK_TEXT = "応答を生成できませんでした。お手数ですが、もう一度お試しください。"
BLOCKED_TEXT = "安全性の判定により応答を生成できませんでした。内容を変えてお試しください。"
# フィルタでブロックされた応答はリトライしても同じ結果になる
BLOCKED_FINISH_REASONS = frozenset(
    {
        types.FinishReason.SAFETY,
        types.FinishReason.BLOCKLIST,
        types.FinishReason.PROHIBITED_CONTENT,
        types.FinishReason.SPII,
    }
)
BLOCKED_REASONS = frozenset(
    {
        types.BlockedReason.SAFETY,
        types.BlockedReason.BLOCKLIST,
        types.BlockedReason.PROHIBITED_CONTENT,
        types.BlockedReason.IMAGE_SAFETY,
        types.BlockedReason.MODEL_ARMOR,
        types.BlockedReason.JAILBREAK,
    }
)
# 親は error_code が立っている応答しか見ないので、STOP / OTHER を足しても正常応答は素通りする
MODEL_ERRORS = [
    types.FinishReason.MALFORMED_FUNCTION_CALL,
    types.FinishReason.STOP,
    types.FinishReason.OTHER,
]


def has_no_usable_part(llm_response: LlmResponse) -> bool:
    if llm_response.partial or llm_response.interrupted:
        return False
    parts = llm_response.content.parts if llm_response.content else None
    return not any(
        (part.text and part.text.strip() and not part.thought)
        or part.function_call
        or part.function_response
        or part.inline_data
        or part.executable_code
        or part.code_execution_result
        or part.file_data
        for part in (parts or [])
    )


class EmptyTurnRetryPlugin(ReflectAndRetryModelPlugin):
    # ADK が error_code を立てるのは after_model_callback より後 (base_llm_flow.py の _postprocess_async)。
    # 親のリトライに乗せるには先に立てる必要がある
    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: LlmResponse
    ) -> LlmResponse | None:
        if has_no_usable_part(llm_response):
            if llm_response.finish_reason in BLOCKED_FINISH_REASONS or llm_response.error_code in BLOCKED_REASONS:
                reason = llm_response.finish_reason or llm_response.error_code
                logger.warning("フィルタでブロックされました (%s)。定型文を返します", reason)
                return text_response(BLOCKED_TEXT)
            if not llm_response.error_code:
                llm_response.error_code = NO_USABLE_PART
                if llm_response.finish_reason is None:
                    llm_response.finish_reason = types.FinishReason.OTHER

        retried = await super().after_model_callback(callback_context=callback_context, llm_response=llm_response)
        # リトライ上限超過またはリトライ対象外の空応答でも、無言でターンを終えない
        if has_no_usable_part(retried if retried is not None else llm_response):
            if retried is not None:
                logger.warning("リトライ %d 回で復帰できませんでした。定型文を返します", MAX_RETRIES)
            else:
                logger.warning(
                    "リトライ対象外の空応答でした (finish_reason=%s, error_code=%s)。定型文を返します",
                    llm_response.finish_reason,
                    llm_response.error_code,
                )
            return text_response(FALLBACK_TEXT)
        return retried


def build_reflect_retry_plugin() -> EmptyTurnRetryPlugin:
    # 上限超過で例外にすると一時的な失敗が実行全体の中断になるため、定型文を返す側に倒す
    return EmptyTurnRetryPlugin(
        max_retries=MAX_RETRIES, throw_exception_if_retry_exceeded=False, on_model_errors=MODEL_ERRORS
    )
