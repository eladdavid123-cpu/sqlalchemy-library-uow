# SQLAlchemy Library System (Repository & Unit of Work)

A Python library borrowing system built with **SQLAlchemy ORM** alongside the **Repository** and **Unit of Work** patterns. `Member` acts as the aggregate root, managing borrowing limits, duplicate active loans, returns, and overdue fine calculations within per-operation database transactions.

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
