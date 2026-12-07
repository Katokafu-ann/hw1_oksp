from functools import lru_cache
from hashlib import sha256
from typing import Literal

from fastapi import HTTPException, UploadFile
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Book, BookFile

FileKind = Literal["cover", "scan"]
MAX_BYTES = 16 * 1024 * 1024
MIME_TYPES = {"cover": "image/png", "scan": "application/pdf"}
SIGNATURES = {"cover": b"\x89PNG\r\n\x1a\n", "scan": b"%PDF-"}
EXTENSIONS = {"cover": "png", "scan": "pdf"}


@lru_cache(maxsize=1)
def storage():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        region_name="us-east-1",
        config=Config(
            s3={"addressing_style": "path"},
            connect_timeout=3,
            read_timeout=10,
        ),
    )


def upload_object(record: BookFile, payload: bytes) -> str:
    key = f"books/{record.book_id}/{record.kind}-{record.sha256}.{EXTENSIONS[record.kind]}"
    storage().put_object(
        Bucket=settings.s3_bucket, Key=key, Body=payload, ContentType=MIME_TYPES[record.kind]
    )
    return key


def save_file(db: Session, book_id: int, kind: FileKind, upload: UploadFile) -> BookFile:
    book = db.scalar(select(Book).where(Book.id == book_id).with_for_update())
    if book is None:
        raise HTTPException(404, "book not found")
    payload = upload.file.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise HTTPException(413, "file exceeds 16 MiB")
    if not payload.startswith(SIGNATURES[kind]):
        raise HTTPException(415, f"expected {MIME_TYPES[kind]}")

    record = db.get(BookFile, (book_id, kind))
    if record is None:
        record = BookFile(book_id=book_id, kind=kind)
        db.add(record)
    record.size_bytes = len(payload)
    record.sha256 = sha256(payload).hexdigest()
    if settings.book_files_in_postgres:
        record.payload = payload
        record.object_key = None
    else:
        record.object_key = upload_object(record, payload)
        record.payload = None
    db.commit()
    return record


def download_file(db: Session, book_id: int, kind: FileKind):
    record = db.get(BookFile, (book_id, kind))
    if record is None:
        raise HTTPException(404, "file not found")
    headers = {
        "Content-Length": str(record.size_bytes),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
        "Content-Disposition": f'{"inline" if kind == "cover" else "attachment"}; filename="{kind}.{EXTENSIONS[kind]}"',
    }
    if record.object_key is None:
        return Response(record.payload, media_type=MIME_TYPES[kind], headers=headers)

    body = storage().get_object(Bucket=settings.s3_bucket, Key=record.object_key)["Body"]

    def stream():
        try:
            yield from body.iter_chunks(chunk_size=64 * 1024)
        finally:
            body.close()

    return StreamingResponse(stream(), media_type=MIME_TYPES[kind], headers=headers)
