#!/usr/bin/env python3
"""Import an Amazon list CSV into the local bookshelf database using upsert."""

import csv
import os
import sys

# Add parent directory to path for server import
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from server import connect, DB_PATH

CSV_PATH = "../exports/amazon_reading_list.csv"

def main():
    if not os.path.exists(CSV_PATH):
        print(f"File {CSV_PATH} not found.")
        return

    with open(CSV_PATH, mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        books = list(reader)

    if not books:
        print("No books found in CSV.")
        return

    conn = connect()
    try:
        inserted = 0
        updated = 0
        
        for book in books:
            title = book.get('Title', '')
            author = book.get('Author', '')
            published_date = book.get('Publishing Date', 'Unknown')
            book_format = book.get('format', '') # Not in current CSV, but for completeness

            # Check if book exists
            row = conn.execute(
                "SELECT id FROM books WHERE title = ? AND author = ?", 
                (title, author)
            ).fetchone()

            if row:
                # Update existing record (keep status and notes)
                conn.execute(
                    "UPDATE books SET published_date = ?, format = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?",
                    (published_date, book_format, row['id'])
                )
                updated += 1
            else:
                # Insert new record
                conn.execute(
                    "INSERT INTO books (title, author, status, format, published_date, notes) VALUES (?, ?, 'want', ?, ?, '')",
                    (title, author, book_format, published_date)
                )
                inserted += 1
        
        conn.commit()
        print(f"Import complete: {inserted} books inserted, {updated} books updated.")
    except Exception as e:
        print(f"An error occurred: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    main()
