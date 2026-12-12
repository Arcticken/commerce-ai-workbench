import uuid
from io import BytesIO
from pathlib import Path
from typing import Any, cast

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pypdf import PdfReader
from sqlalchemy.orm import defer
from sqlmodel import col, func, select

from app.api.deps import CurrentUser, SessionDep
from app.models import (
    KnowledgeDoc,
    KnowledgeDocDetail,
    KnowledgeDocPublic,
    KnowledgeDocsPublic,
    Message,
)

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

ALLOWED_FILE_TYPES = {"txt", "md", "pdf"}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB


def get_owned_doc(
    *, session: SessionDep, current_user: CurrentUser, doc_id: uuid.UUID
) -> KnowledgeDoc:
    doc = session.get(KnowledgeDoc, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.owner_id != current_user.id:
        raise HTTPException(
            status_code=403, detail="Not enough permissions to access this document"
        )
    return doc


def extract_text(*, data: bytes, file_type: str) -> str:
    if file_type == "pdf":
        try:
            reader = PdfReader(BytesIO(data))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception:
            raise HTTPException(
                status_code=400, detail="Failed to extract text from PDF file"
            )

    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return data.decode("gb18030")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=400, detail="File must be UTF-8 or GB18030 encoded text"
            )


@router.post("/upload", response_model=KnowledgeDocPublic)
async def upload_knowledge_doc(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    file: UploadFile = File(...),
) -> Any:
    """
    Upload a .txt, .md or .pdf document and store its extracted text.
    """
    filename = Path(file.filename or "").name
    file_type = Path(filename).suffix.lower().lstrip(".")

    if file_type not in ALLOWED_FILE_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Invalid file format. Only .txt, .md and .pdf files are allowed",
        )

    data = await file.read(MAX_FILE_SIZE + 1)
    if len(data) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400, detail="File is too large. Maximum size is 5 MB"
        )

    content = extract_text(data=data, file_type=file_type).strip()

    doc = KnowledgeDoc(
        title=(filename or f"Untitled.{file_type}")[:255],
        file_type=file_type,
        content=content,
        char_count=len(content),
        owner_id=current_user.id,
    )
    session.add(doc)
    session.commit()
    session.refresh(doc)
    return doc


@router.get("/", response_model=KnowledgeDocsPublic)
def read_knowledge_docs(
    session: SessionDep,
    current_user: CurrentUser,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
) -> Any:
    """
    Retrieve metadata for the current user's knowledge base documents.
    """
    count_statement = (
        select(func.count())
        .select_from(KnowledgeDoc)
        .where(KnowledgeDoc.owner_id == current_user.id)
    )
    count = session.exec(count_statement).one()

    statement = (
        select(KnowledgeDoc)
        .options(defer(cast("Any", KnowledgeDoc.content)))
        .where(KnowledgeDoc.owner_id == current_user.id)
        .order_by(col(KnowledgeDoc.created_at).desc())
        .offset(skip)
        .limit(limit)
    )
    docs = session.exec(statement).all()

    docs_public = [KnowledgeDocPublic.model_validate(doc) for doc in docs]
    return KnowledgeDocsPublic(data=docs_public, count=count)


@router.get("/{doc_id}", response_model=KnowledgeDocDetail)
def read_knowledge_doc(
    *, session: SessionDep, current_user: CurrentUser, doc_id: uuid.UUID
) -> Any:
    """
    Get a single document including its full extracted text.
    """
    return get_owned_doc(session=session, current_user=current_user, doc_id=doc_id)


@router.delete("/{doc_id}", response_model=Message)
def delete_knowledge_doc(
    *, session: SessionDep, current_user: CurrentUser, doc_id: uuid.UUID
) -> Any:
    """
    Delete one of the current user's documents.
    """
    doc = get_owned_doc(session=session, current_user=current_user, doc_id=doc_id)
    session.delete(doc)
    session.commit()
    return Message(message="Document deleted successfully")
