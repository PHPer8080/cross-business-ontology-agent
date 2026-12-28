from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.genai import types


def build_root_guard():
    def limit_root_input(callback_context: CallbackContext, llm_request: LlmRequest) -> None:
        # ADK は他のエージェントのツール引数や結果もテキストに変換して履歴に含める。
        content = callback_context.user_content
        parts = [types.Part(text=p.text) for p in (content.parts or []) if p.text and not p.thought] if content else []
        llm_request.contents = [types.Content(role="user", parts=parts)] if parts else []

    return limit_root_input
