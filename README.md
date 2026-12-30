# SQLAlchemy Library System (Repository & Unit of Work)

A Python library borrowing system built with **SQLAlchemy ORM** alongside the **Repository** and **Unit of Work** patterns. `Member` acts as the aggregate root, managing borrowing limits, duplicate active loans, returns, and overdue fine calculations within per-operation database transactions.

## Schema

```mermaid
erDiagram
    Members ||--o{ BorrowingRecords : has
    Books ||--o{ BorrowingRecords : "appears in"
    Members {
        string id PK
        string first_name
        string last_name
        datetime date_of_birth
    }
    BorrowingRecords {
        int id PK
        string member_id FK
        int book_id FK
        datetime borrowing_time
        datetime return_time "empty while on loan"
    }
    Books {
        int id PK
        string title
        string author_name
        int prod_year
    }
```

## How Lending a Book Works

```mermaid
flowchart LR
    A[LibraryService] --> B[Open UnitOfWork]
    B --> C[Load book and member<br/>from the repositories]
    C --> D{Book available and<br/>under 5 loans?}
    D -->|yes| E[Add borrowing record] --> F[Commit]
    D -->|no| G[Raise ValueError] --> H[Rollback]
```

## Architecture & Domain Model

- **Entities (`Book`, `Member`, `BorrowingRecord`)**
  - `Member` serves as the aggregate root and eagerly loads associated `borrowing_records` and `book` relationships.
  - Enforces up to **5 active (unreturned) borrowed books** per member and blocks borrowing a book that is already on loan to any member.
  - `BorrowingRecord.return_book()` sets `return_time` and computes overdue fines (30-day grace period, 10 NIS/day base rate, 20 NIS/day for books from `prod_year >= 2020`, and 50% discount for members under age 18).
- **Repositories (`BaseRepository`, `MemberRepository`, `BookRepository`)**
  - Encapsulate query and persistence operations for members and books.
- **Transaction & Service Layer (`UnitOfWork`, `LibraryService`)**
  - `UnitOfWork` manages SQLAlchemy session lifecycle (`commit` on success, `rollback` on exception, `close` in `finally`).
  - `LibraryService` exposes use-case methods (`create_member`, `create_book`, `lend_book_to_member`, `return_book_from_member`, `get_unreturned_books_for_member`), each scoped to its own `UnitOfWork` transaction.

## Setup & Usage

### Prerequisites
- Python 3.10+

### Installation

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Example

Runs in memory with SQLite, so no database server is needed.

```python
import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.library_system import Base, LibraryService

engine = create_engine("sqlite://", poolclass=StaticPool)
Base.metadata.create_all(engine)
library = LibraryService(sessionmaker(bind=engine))

library.create_member("m1", "Dana", "Levi", datetime.datetime(2000, 5, 1))
library.create_member("m2", "Noam", "Cohen", datetime.datetime(1998, 1, 1))
library.create_book("The Hobbit", "J. R. R. Tolkien", 1937)

library.lend_book_to_member("m1", 1)
library.get_unreturned_books_for_member("m1")   # ['The Hobbit']
library.return_book_from_member("m1", 1)        # 0.0, returned on time
```

Calling `lend_book_to_member("m2", 1)` while the book is on loan raises `ValueError: Book is already on loan`.
