#!/usr/bin/env python3
"""Import an Amazon list CSV into the local bookshelf database."""

import csv
from datetime import datetime
from pathlib import Path
from server import connect, DB_PATH

def import_from_csv(csv_path):
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    with open(csv_path, mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        books = list(reader)

    conn = connect()
    try:
        # Clear existing database
        conn.execute("DELETE FROM books")
        
        # Prepare data for insertion
        now = datetime.now().strftime("%Y-%m-%dT%H:%M:%fZ")
        
        data = [
            (
                row.get('Title', 'Unknown'), 
                row.get('Author', 'Unknown'), 
                'want', 
                '', 
                row.get('Publishing Date', 'Unknown'),
                '',
                now, 
                now
            )
            for row in books
        ]
        
        conn.executemany(
            """
            INSERT INTO books (title, author, status, format, published_date, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            data,
        )
        conn.commit()
    finally:
        conn.close()
    return len(books)

def main():
    csv_path = Path("bookshelf/amazon_reading_list.csv")
    try:
        count = import_from_csv(csv_path)
        print(f"Successfully cleared database and imported {count} books from {csv_path.name}")
    except Exception as e:
        print(f"Error importing books: {e}")

if __name__ == "__main__":
    main()
