import uuid
from datetime import UTC, date, datetime

from pydantic import EmailStr
from sqlmodel import Field, Relationship, SQLModel


def get_datetime_utc() -> datetime:
    return datetime.now(UTC)


# Shared properties
class UserBase(SQLModel):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    is_active: bool = True
    is_superuser: bool = False
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on creation
class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)


class UserRegister(SQLModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on update, all are optional
class UserUpdate(SQLModel):
    email: EmailStr | None = Field(default=None, max_length=255)
    is_active: bool | None = None
    is_superuser: bool | None = None
    full_name: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class UserUpdateMe(SQLModel):
    full_name: str | None = Field(default=None, max_length=255)
    email: EmailStr | None = Field(default=None, max_length=255)


class UpdatePassword(SQLModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


# Database model, database table inferred from class name
class User(UserBase, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    hashed_password: str
    created_at: datetime | None = Field(default_factory=get_datetime_utc)
    knowledge_docs: list["KnowledgeDoc"] = Relationship(  # noqa: UP037
        back_populates="owner", cascade_delete=True
    )
    chat_messages: list["ChatMessage"] = Relationship(  # noqa: UP037
        back_populates="owner", cascade_delete=True
    )
    daily_chat_count: int = Field(default=0)
    last_chat_date: date | None = Field(default=None)


# Properties to return via API, id is always required
class UserPublic(UserBase):
    id: uuid.UUID
    created_at: datetime | None = None


class UsersPublic(SQLModel):
    data: list[UserPublic]
    count: int


# Generic message
class Message(SQLModel):
    message: str


# JSON payload containing access token
class Token(SQLModel):
    access_token: str
    token_type: str = "bearer"


# Contents of JWT token
class TokenPayload(SQLModel):
    sub: str | None = None


class NewPassword(SQLModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


# Database model for uploaded knowledge base documents
class KnowledgeDoc(SQLModel, table=True):
    __tablename__ = "knowledgedoc"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    title: str = Field(max_length=255)
    file_type: str = Field(max_length=16)
    content: str
    char_count: int
    created_at: datetime = Field(default_factory=get_datetime_utc)
    owner_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE", index=True
    )
    owner: User | None = Relationship(back_populates="knowledge_docs")


# Metadata returned in document lists (content omitted for performance)
class KnowledgeDocPublic(SQLModel):
    id: uuid.UUID
    title: str
    file_type: str
    char_count: int
    created_at: datetime
    owner_id: uuid.UUID


class KnowledgeDocDetail(KnowledgeDocPublic):
    content: str


class KnowledgeDocsPublic(SQLModel):
    data: list[KnowledgeDocPublic]
    count: int


# Database model for AI Operations Assistant chat messages
class ChatMessage(SQLModel, table=True):
    __tablename__ = "chatmessage"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    owner_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE", index=True
    )
    role: str = Field(max_length=16)
    content: str
    created_at: datetime = Field(default_factory=get_datetime_utc)
    owner: User | None = Relationship(back_populates="chat_messages")


# Properties to return via API for a single chat message
class ChatMessagePublic(SQLModel):
    id: uuid.UUID
    role: str
    content: str
    created_at: datetime


class ChatMessagesPublic(SQLModel):
    data: list[ChatMessagePublic]
    count: int


# Remaining daily quota for the AI assistant
class ChatQuotaPublic(SQLModel):
    used: int
    limit: int
    remaining: int


# Question sent by the frontend to the streaming endpoint
class ChatQuestion(SQLModel):
    question: str = Field(min_length=1, max_length=4000)
    doc_ids: list[uuid.UUID] | None = None
