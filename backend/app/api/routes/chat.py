import json
import logging
import uuid
from collections.abc import Generator
from datetime import date
from typing import Any, cast

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from google import genai
from google.genai import types
from sqlalchemy import delete
from sqlmodel import Session, col, select

from app.api.deps import CurrentUser, SessionDep
from app.core.config import settings
from app.core.db import engine
from app.models import (
    ChatMessage,
    ChatMessagePublic,
    ChatMessagesPublic,
    ChatQuestion,
    ChatQuotaPublic,
    KnowledgeDoc,
    Message,
    User,
)

router = APIRouter(prefix="/chat", tags=["chat"])

logger = logging.getLogger(__name__)

# Keep the reference context within a safe size for a single free-tier request
MAX_CONTEXT_CHARS = 40_000
MAX_DOCS = 20
HISTORY_TURNS = 10

SYSTEM_PROMPT = (
    "你是一名专业的「AI 运营助手」，负责基于用户提供的知识库文档回答问题。\n"
    "规则：\n"
    "1. 优先依据下方参考资料作答，并在关键结论处标注来源文档名，例如「（来源：手册.txt）」。\n"
    "2. 如果参考资料中没有相关信息，明确说明「参考资料中未提及」，再给出合理的通用建议。\n"
    "3. 使用简体中文，结构清晰，可使用列表或小标题，避免冗长空话。\n"
)


def refresh_quota(user: User) -> None:
    """Reset the daily counter when the user starts a new day."""
    today = date.today()
    if user.last_chat_date != today:
        user.daily_chat_count = 0
        user.last_chat_date = today


def used_today(user: User) -> int:
    return user.daily_chat_count if user.last_chat_date == date.today() else 0


def get_selected_docs(
    *, session: Session, current_user: User, doc_ids: list[uuid.UUID] | None
) -> list[KnowledgeDoc]:
    # Always scoped to the current user so other users' documents can't leak in.
    statement = select(KnowledgeDoc).where(KnowledgeDoc.owner_id == current_user.id)
    if doc_ids:
        statement = statement.where(col(KnowledgeDoc.id).in_(doc_ids))

    docs = list(session.exec(statement).all())

    if doc_ids:
        found = {doc.id for doc in docs}
        missing = [str(doc_id) for doc_id in doc_ids if doc_id not in found]
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"Knowledge document not found: {', '.join(missing)}",
            )

    return docs


def build_reference_context(docs: list[KnowledgeDoc]) -> str:
    if not docs:
        return "（没有可用的参考资料）"

    parts: list[str] = []
    total = 0
    for doc in docs[:MAX_DOCS]:
        body = doc.content.strip()
        if not body:
            continue
        remaining = MAX_CONTEXT_CHARS - total
        if remaining <= 0:
            break
        if len(body) > remaining:
            body = body[:remaining] + "\n…（内容过长，已截断）"
        block = f"### 文档《{doc.title}》（{doc.file_type.upper()}）\n{body}\n"
        parts.append(block)
        total += len(block)

    return "\n".join(parts) if parts else "（参考资料为空）"


def recent_history(
    *, session: Session, current_user: User, limit: int = HISTORY_TURNS
) -> list[ChatMessage]:
    statement = (
        select(ChatMessage)
        .where(ChatMessage.owner_id == current_user.id)
        .order_by(col(ChatMessage.created_at).desc())
        .limit(limit)
    )
    messages = list(session.exec(statement).all())
    return list(reversed(messages))


def sse(payload: dict[str, Any]) -> str:
    """Serialize a payload as an SSE `data:` frame."""
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.get("/history", response_model=ChatMessagesPublic)
def read_chat_history(session: SessionDep, current_user: CurrentUser) -> Any:
    """
    Retrieve the current user's chat history in chronological order.
    """
    statement = (
        select(ChatMessage)
        .where(ChatMessage.owner_id == current_user.id)
        .order_by(col(ChatMessage.created_at).asc())
    )
    messages = session.exec(statement).all()

    return ChatMessagesPublic(
        data=[ChatMessagePublic.model_validate(message) for message in messages],
        count=len(messages),
    )


@router.delete("/history", response_model=Message)
def clear_chat_history(session: SessionDep, current_user: CurrentUser) -> Any:
    """
    Delete all of the current user's chat messages.
    """
    session.execute(
        delete(ChatMessage).where(
            ChatMessage.owner_id == current_user.id  # type: ignore[arg-type]
        )
    )
    session.commit()
    return Message(message="Chat history cleared")


@router.get("/quota", response_model=ChatQuotaPublic)
def read_chat_quota(*, current_user: CurrentUser) -> Any:
    """
    Return how many free messages the user has consumed today.
    """
    used = used_today(current_user)
    limit = settings.DAILY_CHAT_QUOTA
    return ChatQuotaPublic(used=used, limit=limit, remaining=max(0, limit - used))


@router.post("/stream")
def stream_chat(
    *, session: SessionDep, current_user: CurrentUser, body: ChatQuestion
) -> StreamingResponse:
    """
    Answer a question about the user's knowledge base, streaming the reply as SSE.
    """
    # Daily quota check happens before anything else, including the model call.
    refresh_quota(current_user)
    if current_user.daily_chat_count >= settings.DAILY_CHAT_QUOTA:
        raise HTTPException(status_code=429, detail="今日免费额度已用完")

    if not settings.GEMINI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="AI assistant is not configured: missing GEMINI_API_KEY",
        )

    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    docs = get_selected_docs(
        session=session, current_user=current_user, doc_ids=body.doc_ids
    )
    context = build_reference_context(docs)

    # Persist the question and charge one message against today's quota.
    user_id = current_user.id
    current_user.daily_chat_count += 1
    session.add(
        ChatMessage(owner_id=user_id, role="user", content=question),
    )
    session.add(current_user)
    session.commit()

    history = recent_history(session=session, current_user=current_user)
    model_contents: list[types.Content] = [
        types.Content(
            role="model" if message.role == "assistant" else "user",
            parts=[types.Part.from_text(text=message.content)],
        )
        for message in history
    ]

    config = types.GenerateContentConfig(
        system_instruction=f"{SYSTEM_PROMPT}\n## 知识库参考资料\n{context}",
        temperature=0.4,
        max_output_tokens=2048,
    )

    def event_stream() -> Generator[str]:
        client = genai.Client(api_key=settings.GEMINI_API_KEY)
        answer_parts: list[str] = []
        try:
            yield sse({"type": "start"})

            for chunk in client.models.generate_content_stream(
                model=settings.GEMINI_MODEL,
                contents=cast(types.ContentListUnion, model_contents),
                config=config,
            ):
                text = chunk.text or ""
                if not text:
                    continue
                answer_parts.append(text)
                yield sse({"type": "delta", "text": text})
        except Exception:  # noqa: BLE001
            logger.exception("AI assistant streaming failed")
            yield sse(
                {
                    "type": "error",
                    "message": "AI 助手暂时不可用，请稍后重试或联系管理员。",
                }
            )
        finally:
            client.close()
            # Also persist on client disconnect (GeneratorExit skips the code below).
            answer = "".join(answer_parts).strip()
            if answer:
                with Session(engine) as write_session:
                    write_session.add(
                        ChatMessage(owner_id=user_id, role="assistant", content=answer)
                    )
                    write_session.commit()

        yield sse({"type": "done"})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
