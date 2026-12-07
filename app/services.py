from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.business import (
    calculate_fine,
    calculate_overdue,
    can_issue_copy,
    can_issue_to_reader,
    due_date_from_issue,
)
from app.models import Book, Copy, Loan, Reader


def reader_has_overdue(db: Session, reader_id: int, today: date | None = None) -> bool:
    today = today or date.today()
    loans = (
        db.query(Loan)
        .filter(Loan.reader_id == reader_id, Loan.returned_at.is_(None))
        .all()
    )
    for loan in loans:
        if calculate_overdue(loan.due_at, None, today) > 0:
            return True
    return False


def issue_loan(db: Session, reader_id: int, copy_id: int, issued_at: date | None = None) -> Loan:
    issued_at = issued_at or date.today()

    reader = db.get(Reader, reader_id)
    if reader is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="reader not found")

    copy = db.get(Copy, copy_id)
    if copy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="copy not found")

    if not can_issue_copy(copy.status):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="copy is not available")

    if not can_issue_to_reader(reader_has_overdue(db, reader_id, issued_at)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="reader has overdue loans",
        )

    loan = Loan(
        reader_id=reader_id,
        copy_id=copy_id,
        issued_at=issued_at,
        due_at=due_date_from_issue(issued_at),
        returned_at=None,
        overdue_days=0,
        fine_amount=0,
    )
    copy.status = "on_loan"
    db.add(loan)
    db.commit()
    db.refresh(loan)
    return (
        db.query(Loan)
        .options(joinedload(Loan.reader), joinedload(Loan.copy).joinedload(Copy.book))
        .filter(Loan.id == loan.id)
        .one()
    )


def return_loan(db: Session, loan_id: int, returned_at: date | None = None) -> Loan:
    returned_at = returned_at or date.today()
    loan = (
        db.query(Loan)
        .options(joinedload(Loan.reader), joinedload(Loan.copy).joinedload(Copy.book))
        .filter(Loan.id == loan_id)
        .one_or_none()
    )
    if loan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="loan not found")
    if loan.returned_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="loan already returned")

    overdue_days = calculate_overdue(loan.due_at, returned_at)
    loan.returned_at = returned_at
    loan.overdue_days = overdue_days
    loan.fine_amount = calculate_fine(overdue_days)
    loan.copy.status = "available"
    db.commit()
    db.refresh(loan)
    return loan


def list_loans(
    db: Session,
    page: int = 1,
    size: int = 20,
    reader_id: int | None = None,
    status_filter: str | None = None,
    q: str | None = None,
) -> tuple[list[Loan], int]:
    if page < 1 or size < 1 or size > 200:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="invalid page or size")

    base = db.query(Loan.id)

    if reader_id is not None:
        base = base.filter(Loan.reader_id == reader_id)

    if status_filter == "open":
        base = base.filter(Loan.returned_at.is_(None))
    elif status_filter == "returned":
        base = base.filter(Loan.returned_at.is_not(None))
    elif status_filter == "overdue":
        today = date.today()
        base = base.filter(Loan.returned_at.is_(None), Loan.due_at < today)
    elif status_filter is not None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="invalid status")

    if q:
        pattern = f"%{q}%"
        base = (
            base.join(Reader, Reader.id == Loan.reader_id)
            .join(Copy, Copy.id == Loan.copy_id)
            .join(Book, Book.id == Copy.book_id)
            .filter(
                (Reader.full_name.ilike(pattern))
                | (Reader.ticket_number.ilike(pattern))
                | (Book.title.ilike(pattern))
                | (Copy.inventory_number.ilike(pattern))
            )
        )

    total = base.with_entities(func.count(func.distinct(Loan.id))).scalar() or 0
    id_rows = (
        base.with_entities(Loan.id)
        .order_by(Loan.id.desc())
        .offset((page - 1) * size)
        .limit(size)
        .all()
    )
    ids = [row[0] for row in id_rows]
    if not ids:
        return [], total

    items = (
        db.query(Loan)
        .options(joinedload(Loan.reader), joinedload(Loan.copy).joinedload(Copy.book))
        .filter(Loan.id.in_(ids))
        .all()
    )
    by_id = {loan.id: loan for loan in items}
    ordered = [by_id[i] for i in ids if i in by_id]
    return ordered, total


def get_loan(db: Session, loan_id: int) -> Loan:
    loan = (
        db.query(Loan)
        .options(joinedload(Loan.reader), joinedload(Loan.copy).joinedload(Copy.book))
        .filter(Loan.id == loan_id)
        .one_or_none()
    )
    if loan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="loan not found")
    return loan


SUMMARY_PAGE_SIZE = 10


def build_summary(db: Session, page: int = 1) -> dict:
    by_book = (
        select(
            Copy.book_id,
            func.count(Loan.id).label("loan_count"),
            func.count(Loan.id).filter(Loan.returned_at.is_(None)).label("on_hand"),
            func.count(Loan.id).filter(
                Loan.returned_at.is_(None), Loan.due_at < date.today()
            ).label("overdue"),
            func.sum(Loan.fine_amount).label("fines"),
            func.min(Loan.id).label("first_loan"),
        )
        .join_from(Loan, Copy, Loan.copy_id == Copy.id)
        .group_by(Copy.book_id)
        .subquery()
    )
    loan_count = func.coalesce(by_book.c.loan_count, 0)
    title_order = Book.title if db.get_bind().dialect.name == "sqlite" else Book.title.collate("C")
    query = (
        select(
            Book.id.label("book_id"), Book.title, Book.author, loan_count.label("loan_count"),
            func.count(Book.id).over().label("book_count"),
            func.coalesce(func.sum(by_book.c.on_hand).over(), 0).label("copies_on_hand"),
            func.coalesce(func.sum(by_book.c.overdue).over(), 0).label("overdue_on_hand"),
            func.coalesce(func.sum(by_book.c.loan_count).over(), 0).label("total_loans"),
            func.coalesce(func.sum(by_book.c.fines).over(), 0).label("total_fines"),
        )
        .outerjoin(by_book, Book.id == by_book.c.book_id)
        .order_by(loan_count.desc(), title_order, by_book.c.first_loan, Book.id)
        .limit(SUMMARY_PAGE_SIZE)
        .offset((page - 1) * SUMMARY_PAGE_SIZE)
    )
    rows = db.execute(query).mappings().all()
    if not rows and page > 1:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "summary page not found")
    return {
        **{
            name: int(rows[0][name]) if rows else 0
            for name in ("copies_on_hand", "overdue_on_hand", "total_loans", "total_fines", "book_count")
        },
        "popular_books": [
            {name: row[name] for name in ("book_id", "title", "author", "loan_count")}
            for row in rows
        ],
    }
