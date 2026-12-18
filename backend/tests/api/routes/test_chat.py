import uuid
from collections.abc import Iterator
from datetime import date
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from app.core.config import settings
from app.models import ChatMessage, KnowledgeDoc, User

STREAM_URL = f"{settings.API_V1_STR}/chat/stream"


def reset_quota(db: Session, user: User) -> None:
    user.daily_chat_count = 0
    user.last_chat_date = None
    db.add(user)
    db.commit()


def get_user_by_email(db: Session, email: str) -> User:
    user = db.exec(select(User).where(User.email == email)).first()
    assert user
    return user


class FakeChunk:
    def __init__(self, text: str) -> None:
        self.text = text


class FakeModels:
    def __init__(self, chunks: list[str]) -> None:
        self.chunks = chunks
        self.calls: list[dict[str, Any]] = []

    def generate_content_stream(self, **kwargs: Any) -> Iterator[FakeChunk]:
        self.calls.append(kwargs)
        for text in self.chunks:
            yield FakeChunk(text)


class FakeClient:
    def __init__(self, chunks: list[str]) -> None:
        self.models = FakeModels(chunks)

    def close(self) -> None:
        pass


def parse_sse(response_text: str) -> list[dict[str, Any]]:
    import json

    events = []
    for frame in response_text.strip().split("\n\n"):
        line = next((ln for ln in frame.split("\n") if ln.startswith("data:")), None)
        if line:
            events.append(json.loads(line[len("data:") :].strip()))
    return events


def test_read_chat_history_empty(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    r = client.get(
        f"{settings.API_V1_STR}/chat/history", headers=normal_user_token_headers
    )
    assert r.status_code == 200
    assert r.json() == {"data": [], "count": 0}


def test_read_chat_quota_default(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    r = client.get(
        f"{settings.API_V1_STR}/chat/quota", headers=normal_user_token_headers
    )
    assert r.status_code == 200
    quota = r.json()
    assert quota["limit"] == settings.DAILY_CHAT_QUOTA
    assert quota["used"] == 0
    assert quota["remaining"] == settings.DAILY_CHAT_QUOTA


def test_stream_requires_configuration(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    db: Session,
) -> None:
    reset_quota(db, get_user_by_email(db, settings.EMAIL_TEST_USER))
    with patch("app.api.routes.chat.settings.GEMINI_API_KEY", ""):
        r = client.post(
            STREAM_URL,
            headers=normal_user_token_headers,
            json={"question": "你好"},
        )
    assert r.status_code == 503


def test_stream_quota_exceeded(
    client: TestClient, normal_user_token_headers: dict[str, str], db: Session
) -> None:
    user = get_user_by_email(db, settings.EMAIL_TEST_USER)
    user.daily_chat_count = settings.DAILY_CHAT_QUOTA
    user.last_chat_date = date.today()
    db.add(user)
    db.commit()

    with patch("app.api.routes.chat.settings.GEMINI_API_KEY", "test-key"):
        r = client.post(
            STREAM_URL,
            headers=normal_user_token_headers,
            json={"question": "你好"},
        )

    assert r.status_code == 429
    assert r.json()["detail"] == "今日免费额度已用完"
    reset_quota(db, user)


def test_stream_rejects_foreign_doc(
    client: TestClient, normal_user_token_headers: dict[str, str], db: Session
) -> None:
    reset_quota(db, get_user_by_email(db, settings.EMAIL_TEST_USER))
    with patch("app.api.routes.chat.settings.GEMINI_API_KEY", "test-key"):
        r = client.post(
            STREAM_URL,
            headers=normal_user_token_headers,
            json={"question": "你好", "doc_ids": [str(uuid.uuid4())]},
        )
    assert r.status_code == 404


def stream_with_fake_model(
    client: TestClient,
    headers: dict[str, str],
    db: Session,
    chunks: list[str],
    doc_ids: list[str] | None = None,
) -> tuple[Any, FakeClient]:
    reset_quota(db, get_user_by_email(db, settings.EMAIL_TEST_USER))
    fake_client = FakeClient(chunks)
    with (
        patch("app.api.routes.chat.settings.GEMINI_API_KEY", "test-key"),
        patch("app.api.routes.chat.genai.Client", return_value=fake_client),
    ):
        r = client.post(
            STREAM_URL,
            headers=headers,
            json={"question": "总结一下手册", "doc_ids": doc_ids},
        )
    return r, fake_client


def test_stream_success_persists_messages(
    client: TestClient, normal_user_token_headers: dict[str, str], db: Session
) -> None:
    r, fake_client = stream_with_fake_model(
        client, normal_user_token_headers, db, ["你好，", "这是回答。"]
    )

    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(r.text)
    assert events[0] == {"type": "start"}
    assert [e for e in events if e["type"] == "delta"] == [
        {"type": "delta", "text": "你好，"},
        {"type": "delta", "text": "这是回答。"},
    ]
    assert events[-1] == {"type": "done"}

    assert fake_client.models.calls[0]["model"] == settings.GEMINI_MODEL

    user = get_user_by_email(db, settings.EMAIL_TEST_USER)
    assert user.daily_chat_count == 1

    messages = db.exec(
        select(ChatMessage)
        .where(ChatMessage.owner_id == user.id)
        .order_by(col(ChatMessage.created_at))
    ).all()
    assert [(m.role, m.content) for m in messages] == [
        ("user", "总结一下手册"),
        ("assistant", "你好，这是回答。"),
    ]

    quota = client.get(
        f"{settings.API_V1_STR}/chat/quota", headers=normal_user_token_headers
    ).json()
    assert quota["remaining"] == settings.DAILY_CHAT_QUOTA - 1


def test_stream_scopes_docs_to_owner(
    client: TestClient, normal_user_token_headers: dict[str, str], db: Session
) -> None:
    user = get_user_by_email(db, settings.EMAIL_TEST_USER)
    doc = KnowledgeDoc(
        title="运营手册.txt",
        file_type="txt",
        content="重要流程：先审核再发布。",
        char_count=11,
        owner_id=user.id,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    r, fake_client = stream_with_fake_model(
        client,
        normal_user_token_headers,
        db,
        ["根据手册…"],
        doc_ids=[str(doc.id)],
    )

    assert r.status_code == 200
    instruction = fake_client.models.calls[0]["config"].system_instruction
    assert "运营手册.txt" in instruction
    assert "先审核再发布" in instruction


def test_clear_chat_history(
    client: TestClient, normal_user_token_headers: dict[str, str], db: Session
) -> None:
    r, _ = stream_with_fake_model(client, normal_user_token_headers, db, ["回答"])
    assert r.status_code == 200

    user = get_user_by_email(db, settings.EMAIL_TEST_USER)
    r = client.delete(
        f"{settings.API_V1_STR}/chat/history", headers=normal_user_token_headers
    )
    assert r.status_code == 200
    assert (
        db.exec(select(ChatMessage).where(ChatMessage.owner_id == user.id)).all() == []
    )
