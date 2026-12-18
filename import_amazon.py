#!/usr/bin/env python3
"""Import an Amazon list PDF into the local bookshelf database."""

import re
import subprocess
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

from server import DB_PATH, connect

FORMATS = r"Hardcover|Paperback|Kindle Edition|Mass Market Paperback"
AUTHOR_RE = re.compile(rf"^by (.+) \(({FORMATS})\)$")
DATE_RE = re.compile(r"^Item added ([A-Z][a-z]+ \d{1,2}, \d{4})$")
STOP_TITLES = {
    "Best Seller",
    "Move",
    "Wish List Private",
    "My Book List Public",
    "End of list",
}


def pdf_text(path):
    script = f'''
import PDFKit
import Foundation
let url = URL(fileURLWithPath: {str(path)!r})
guard let doc = PDFDocument(url: url) else {{
  fputs("failed to open pdf\\n", stderr)
  exit(1)
}}
for i in 0..<doc.pageCount {{
  if let page = doc.page(at: i), let s = page.string {{
    print(s)
  }}
}}
'''
    result = subprocess.run(
        ["swift", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def lines_from_text(text):
    cleaned = []
    for line in text.splitlines():
        line = unicodedata.normalize("NFKC", line).strip()
        if line:
            cleaned.append(line)
    return cleaned


def looks_like_meta(line):
    if line.startswith(
        (
            "Price dropped",
            "Format :",
            "Add to Cart",
            "Buy now",
            "See all",
            "Submit",
            "Item added",
            "$",
            "FREE",
            "You pay",
            "& FREE",
            "(was $",
            "with coupon",
            "Overnight",
            "Today ",
            "+ $",
        )
    ):
        return True
    if "delivery" in line.lower() or "shipping" in line.lower() or "Prime" in line:
        return True
    if re.fullmatch(r"[\d,]+", line):
        return True
    if re.fullmatch(r"\d+\.\d{2}", line):
        return True
    return False


def parse_books(text):
    lines = lines_from_text(text)
    books = []
    for index, line in enumerate(lines):
        date_match = DATE_RE.match(line)
        if not date_match:
            continue
        cursor = index - 1
        author = None
        book_format = None
        while cursor >= 0 and looks_like_meta(lines[cursor]):
            format_match = re.search(rf"Format : ({FORMATS})", lines[cursor])
            if format_match:
                book_format = format_match.group(1)
            cursor -= 1
        if cursor < 0:
            continue
        author_match = AUTHOR_RE.match(lines[cursor])
        if not author_match:
            continue
        author = author_match.group(1).strip()
        book_format = book_format or author_match.group(2)
        cursor -= 1
        title_parts = []
        while cursor >= 0 and lines[cursor] not in STOP_TITLES and not looks_like_meta(lines[cursor]):
            if lines[cursor].startswith("©") or lines[cursor].startswith("Customer Service"):
                break
            title_parts.append(lines[cursor])
            cursor -= 1
        title = re.sub(r"\s+", " ", " ".join(reversed(title_parts))).strip()
        title = title.replace("Ii Bell Antonio", "Il Bell'Antonio")
        if not title:
            continue
        added = datetime.strptime(date_match.group(1), "%B %d, %Y")
        books.append(
            {
                "title": title,
                "author": author,
                "format": book_format,
                "added": added,
            }
        )
    return books


def import_books(books):
    # Newer Amazon entries sort first. Same-day order follows the list.
    stamped = []
    for index, book in enumerate(books):
        created = book["added"] + timedelta(seconds=max(0, 5000 - index))
        stamped.append((book, created.strftime("%Y-%m-%dT%H:%M:%S.000Z")))

    conn = connect()
    try:
        existing = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        if existing:
            raise SystemExit(f"Database already has {existing} books; not importing again.")
        conn.executemany(
            """
            INSERT INTO books (title, author, status, format, notes, created_at, updated_at)
            VALUES (?, ?, 'want', ?, '', ?, ?)
            """,
            [
                (book["title"], book["author"], book["format"], created, created)
                for book, created in stamped
            ],
        )
        conn.commit()
    finally:
        conn.close()
    return len(stamped)


def main():
    pdf = Path("/Users/gstarke/Downloads/My Book List - Amazon.com 1.pdf")
    books = parse_books(pdf_text(pdf))
    if len(books) < 50:
        raise SystemExit(f"Only parsed {len(books)} books; refusing to import a partial list.")
    count = import_books(books)
    print(f"Imported {count} books into {DB_PATH}")
    for book in books[:5]:
        print(f"- {book['title']} — {book['author']} ({book['format']})")
    print("...")
    for book in books[-3:]:
        print(f"- {book['title']} — {book['author']} ({book['format']})")


if __name__ == "__main__":
    main()
