"""Copy legacy files to S3, verify their bytes, and then clear PostgreSQL payloads."""

from hashlib import sha256
from pathlib import Path
import sys

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.book_files import storage, upload_object
from app.config import settings
from app.db import SessionLocal, init_schema
from app.models import BookFile


def migrate() -> None:
    init_schema()
    with SessionLocal() as db:
        identifiers = db.execute(
            select(BookFile.book_id, BookFile.kind).where(BookFile.payload.is_not(None))
        ).all()

    for book_id, kind in identifiers:
        with SessionLocal.begin() as db:
            record = db.get(BookFile, (book_id, kind), with_for_update=True)
            if record is None or record.payload is None:
                continue
            key = upload_object(record, record.payload)
            body = storage().get_object(Bucket=settings.s3_bucket, Key=key)["Body"]
            try:
                payload = body.read()
            finally:
                body.close()
            if len(payload) != record.size_bytes or sha256(payload).hexdigest() != record.sha256:
                raise RuntimeError(f"Object failed verification: {key}")
            record.object_key = key
            record.payload = None
        print(f"{key}  {len(payload)} bytes  {sha256(payload).hexdigest()}")


if __name__ == "__main__":
    migrate()
