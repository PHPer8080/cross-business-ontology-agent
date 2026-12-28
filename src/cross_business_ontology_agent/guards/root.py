from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.genai import types

from ..plugins.model_armor import BLOCKED_MESSAGE, UNAVAILABLE_MESSAGE
from ..plugins.reflect_retry import BLOCKED_TEXT, FALLBACK_TEXT
from ..prompts import UNAVAILABLE

FAILED_RESPONSES = {BLOCKED_MESSAGE, UNAVAILABLE_MESSAGE, BLOCKED_TEXT, FALLBACK_TEXT, UNAVAILABLE}


def visible_parts(content: types.Content | None) -> list[types.Part]:
    if not content:
        return []
    return [types.Part(text=p.text) for p in content.parts or [] if p.text and not p.thought]


def build_root_guard():
    def limit_root_input(callback_context: CallbackContext, llm_request: LlmRequest) -> None:
        # ADK は他の Agent のツール結果もユーザー役のテキストに変換するため、変換前の発話者で選ぶ。
        history = []
        user = None
        for event in callback_context.session.events:
            if event.invocation_id == callback_context.invocation_id or event.partial or event.error_code:
                continue
            if event.author == "user":
                user = event
            elif (
                event.author == callback_context.agent_name
                and user is not None
                and user.invocation_id == event.invocation_id
                and event.is_final_response()
            ):
                question = visible_parts(user.content)
                answer = visible_parts(event.content)
                # 遮断された入力を後続ターンの履歴から再送しない。
                if question and answer and "".join(p.text for p in answer).strip() not in FAILED_RESPONSES:
                    history.append(types.Content(role="user", parts=question))
                    history.append(types.Content(role="model", parts=answer))
                user = None

        current = visible_parts(callback_context.user_content)
        llm_request.contents = [*history, types.Content(role="user", parts=current)] if current else []

    return limit_root_input
