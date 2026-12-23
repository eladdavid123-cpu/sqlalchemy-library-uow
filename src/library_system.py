import datetime
from contextlib import AbstractContextManager
from typing import Optional
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Session, declarative_base, relationship

Base = declarative_base()


def _calculate_age(date_of_birth: datetime.datetime, on_date: datetime.datetime) -> int:
    """Calculate age in full years as of a given timestamp."""
    years = on_date.year - date_of_birth.year
    if (on_date.month, on_date.day) < (date_of_birth.month, date_of_birth.day):
        years -= 1
    return years


class Book(Base):
    """ORM entity representing a book in the library catalog."""

    __tablename__ = "Books"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String)
    author_name = Column(String)
    prod_year = Column(Integer)

    def __init__(self, title: str, author_name: str, prod_year: int) -> None:
        self.title = title
        self.author_name = author_name
        self.prod_year = prod_year


class Member(Base):
    """Aggregate root representing a library member and active/past borrowings."""

    __tablename__ = "Members"

    id = Column(String(255), primary_key=True)
    first_name = Column(String)
    last_name = Column(String)
    date_of_birth = Column(DateTime)
    borrowing_records = relationship(
        "BorrowingRecord",
        back_populates="member",
        cascade="all, delete-orphan",
        lazy="joined",
    )

    def __init__(
        self,
        mid: str,
        first_name: str,
        last_name: str,
        date_of_birth: datetime.datetime,
    ) -> None:
        self.id = mid
        self.first_name = first_name
        self.last_name = last_name
        self.date_of_birth = date_of_birth
        self.borrowing_records = []

    def borrow_book(self, book: Book) -> None:
        """Borrow a book if not already held and member has fewer than 5 active loans."""
        active_count = 0
        for record in self.borrowing_records:
            if record.return_time is None:
                if record.book_id == book.id:
                    raise ValueError("Cannot borrow a book that has already been borrowed")
                active_count += 1

        if active_count >= 5:
            raise ValueError("Not allowed to borrow more than 5 books at a time")

        record = BorrowingRecord(self, book, datetime.datetime.now())
        self.borrowing_records.append(record)

    def return_book(self, book_id: int) -> float:
        """Return an unreturned borrowed book and compute any late fee."""
        for record in self.borrowing_records:
            if record.book_id == book_id and record.return_time is None:
                return record.return_book()
        raise ValueError("No unreturned book borrowed with the given book ID")


class BorrowingRecord(Base):
    """ORM entity linking a member, a book, and borrowing/return timestamps."""

    __tablename__ = "BorrowingRecords"

    id = Column(Integer, primary_key=True, autoincrement=True)
    member_id = Column(String(255), ForeignKey("Members.id"))
    member = relationship("Member", back_populates="borrowing_records", lazy="joined")
    book_id = Column(Integer, ForeignKey("Books.id"))
    book = relationship("Book", lazy="joined")
    borrowing_time = Column(DateTime)
    return_time = Column(DateTime)

    def __init__(
        self,
        member: Member,
        book: Book,
        borrowing_time: datetime.datetime,
    ) -> None:
        self.member_id = member.id
        self.book_id = book.id
        self.member = member
        self.book = book
        self.borrowing_time = borrowing_time

    def return_book(self) -> float:
        """Mark the record as returned and calculate overdue fine in NIS."""
        now = datetime.datetime.now()
        self.return_time = now

        elapsed_days = (now - self.borrowing_time).days
        days_borrowed = max(1, elapsed_days)

        if days_borrowed <= 30:
            return 0.0

        overdue_days = days_borrowed - 30
        daily_rate = 20.0 if (self.book and self.book.prod_year is not None and self.book.prod_year >= 2020) else 10.0
        fine = overdue_days * daily_rate

        if self.member and self.member.date_of_birth is not None:
            if _calculate_age(self.member.date_of_birth, now) < 18:
                fine *= 0.5

        return float(fine)


class BaseRepository:
    """Generic repository providing basic CRUD helpers for an ORM entity."""

    def __init__(self, session: Session, model_class) -> None:
        self.session = session
        self.model_class = model_class

    def get_by_id(self, entity_id):
        return (
            self.session.query(self.model_class)
            .filter(self.model_class.id == entity_id)
            .first()
        )

    def get_all(self):
        return self.session.query(self.model_class).all()

    def delete(self, entity) -> None:
        self.session.delete(entity)

    def add(self, entity) -> None:
        self.session.add(entity)


class MemberRepository(BaseRepository):
    """Repository for querying and persisting Member aggregates."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, Member)

    def get_borrowed_books(self, member_id: str) -> list[int]:
        """Return IDs of books currently borrowed (unreturned) by the member."""
        member = self.get_by_id(member_id)
        if member is None:
            return []
        return [
            record.book_id
            for record in member.borrowing_records
            if record.return_time is None and record.book_id is not None
        ]


class BookRepository(BaseRepository):
    """Repository for querying and persisting Book entities."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, Book)

    def get_titles_by_id(self, book_ids: list[int]) -> list[str]:
        """Return titles corresponding to the given book IDs."""
        titles: list[str] = []
        for book_id in book_ids:
            book = self.get_by_id(book_id)
            if book is not None and book.title is not None:
                titles.append(book.title)
        return titles

    def is_on_loan(self, book_id: int) -> bool:
        """Return True if any member currently holds the book."""
        return (
            self.session.query(BorrowingRecord)
            .filter(
                BorrowingRecord.book_id == book_id,
                BorrowingRecord.return_time.is_(None),
            )
            .first()
            is not None
        )


class UnitOfWork(AbstractContextManager):
    """Manages a transactional SQLAlchemy session and exposes repositories."""

    def __init__(self, SessionFactory) -> None:
        self.SessionFactory = SessionFactory
        self.session: Optional[Session] = None
        self.member_repo: Optional[MemberRepository] = None
        self.book_repo: Optional[BookRepository] = None

    def __enter__(self) -> "UnitOfWork":
        self.session = self.SessionFactory()
        self.member_repo = MemberRepository(self.session)
        self.book_repo = BookRepository(self.session)
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        if self.session is None:
            return
        try:
            if exc_type is None:
                self.session.commit()
            else:
                self.session.rollback()
        finally:
            self.session.close()


class LibraryService:
    """Application service coordinating library use cases within scoped transactions."""

    def __init__(self, SessionFactory) -> None:
        self.SessionFactory = SessionFactory
        self.uow = UnitOfWork(SessionFactory)

    def create_member(
        self,
        mid: str,
        first_name: str,
        last_name: str,
        date_of_birth: datetime.datetime,
    ) -> None:
        member = Member(mid, first_name, last_name, date_of_birth)
        with UnitOfWork(self.SessionFactory) as uow:
            uow.member_repo.add(member)

    def create_book(self, title: str, author_name: str, prod_year: int) -> None:
        book = Book(title, author_name, prod_year)
        with UnitOfWork(self.SessionFactory) as uow:
            uow.book_repo.add(book)

    def lend_book_to_member(self, member_id: str, book_id: int) -> None:
        with UnitOfWork(self.SessionFactory) as uow:
            book = uow.book_repo.get_by_id(book_id)
            if book is None:
                raise ValueError("Book not found in library")

            member = uow.member_repo.get_by_id(member_id)
            if member is None:
                raise ValueError("Member not found in library")

            if uow.book_repo.is_on_loan(book_id):
                raise ValueError("Book is already on loan")

            member.borrow_book(book)

    def return_book_from_member(self, member_id: str, book_id: int) -> float:
        with UnitOfWork(self.SessionFactory) as uow:
            member = uow.member_repo.get_by_id(member_id)
            if member is None:
                raise ValueError("Member not found in library")
            return member.return_book(book_id)

    def get_unreturned_books_for_member(self, member_id: str) -> list[str]:
        with UnitOfWork(self.SessionFactory) as uow:
            borrowed_ids = uow.member_repo.get_borrowed_books(member_id)
            return uow.book_repo.get_titles_by_id(borrowed_ids)
