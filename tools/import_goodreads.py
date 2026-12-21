#!/usr/bin/env python3
"""Script to import Goodreads library export CSV into the books database."""

import csv
import sqlite3
import os
import urllib.request
import urllib.parse
import json
from datetime import datetime

# Default paths
DB_PATH = 'data/books.db'
CSV_PATH = 'exports/goodreads_library_export.csv'

def init_db():
    """Initialize the database schema and ensure the reader exists."""
    if not os.path.exists('data'):
        os.makedirs('data')
        
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Create readers table
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS readers (
            id INTEGER PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            date_added TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )
        """
    )
    # Create books table
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY,
            reader_id INTEGER REFERENCES readers(id),
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'want'
                CHECK (status IN ('want', 'reading', 'finished')),
            format TEXT NOT NULL DEFAULT '',
            published_date TEXT NOT NULL,
            progress_value INTEGER NOT NULL DEFAULT 0,
            progress_type TEXT NOT NULL DEFAULT 'percent' CHECK (progress_type IN ('percent', 'page')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )
        """
    )
    
    # Ensure reader 1 exists for the import
    cursor.execute("INSERT OR IGNORE INTO readers (id, email) VALUES (1, 'user@example.com')")
    
    conn.commit()
    conn.close()
    print("Database initialized.")

def date_to_iso(date_str):
    """Convert Goodreads date format (YYYY/MM/DD) to ISO format."""
    if not date_str or not date_str.strip():
        return None
    try:
        dt = datetime.strptime(date_str.strip(), '%Y/%m/%d')
        return dt.strftime('%Y-%m-%dT00:00:00Z')
    except ValueError:
        return None

def normalize_date(date_str):
    """Normalize date strings to YYYY-MM-DD."""
    if not date_str:
        return "Unknown"
    parts = date_str.split("-")
    if len(parts) == 3:
        return date_str  # YYYY-MM-DD
    if len(parts) == 2:
        return f"{parts[0]}-{parts[1]}-01"  # YYYY-MM -> YYYY-MM-01
    if len(parts) == 1 and len(parts[0]) == 4 and parts[0].isdigit():
        return f"{parts[0]}-01-01"  # YYYY -> YYYY-01-01
    return date_str

def get_publish_date(title, author):
    """Fetch the publishing date using Google Books API."""
    api_key = os.environ.get("GOOGLE_BOOKS_API_KEY")
    endpoint = "https://www.googleapis.com/books/v1/volumes"
    query = f"intitle:{urllib.parse.quote(title)}+inauthor:{urllib.parse.quote(author)}"
    url = f"{endpoint}?q={query}&printType=books&maxResults=1"
    if api_key:
        url += f"&key={urllib.parse.quote(api_key)}"
    try:
        with urllib.request.urlopen(url) as response:
            data = json.loads(response.read().decode('utf-8'))
            if "items" in data and data["items"]:
                published_date = data["items"][0].get("volumeInfo", {}).get("publishedDate")
                if published_date:
                    return normalize_date(published_date)
    except Exception as e:
        print(f"Error fetching {title}: {e}")
    return None

def import_books(csv_path=CSV_PATH, db_path=DB_PATH):
    """Import books from Goodreads CSV to the SQLite database."""
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return 0

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    status_map = {
        'read': 'finished',
        'currently-reading': 'reading',
        'to-read': 'want'
    }

    books_imported = 0

    with open(csv_path, mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            title = row.get('Title', '').strip()
            author = row.get('Author', '').strip()
            if not title or not author:
                continue

            status = status_map.get(row.get('Exclusive Shelf', '').strip(), 'want')
            fmt = row.get('Binding', '').strip()
            
            print(f"Looking up date for: {title} by {author}...", end=" ")
            pub_date = get_publish_date(title, author)
            if pub_date:
                print(f"Found: {pub_date}")
            else:
                year = row.get('Year Published', '').strip()
                pub_date = f"{year}-01-01" if year else "Unknown"
                print(f"Not found. Using CSV value: {pub_date}")
            
            notes = row.get('My Review', '').strip()
            
            added_date = date_to_iso(row.get('Date Added', ''))
            read_date = date_to_iso(row.get('Date Read', ''))
            
            created_at = added_date if added_date else datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%fZ')
            updated_at = read_date if read_date else created_at

            # Upsert logic: check if book already exists for this reader
            cursor.execute(
                "SELECT id FROM books WHERE reader_id = 1 AND title = ? AND author = ?",
                (title, author)
            )
            existing_book = cursor.fetchone()

            if existing_book:
                book_id = existing_book[0]
                cursor.execute(
                    """
                    UPDATE books 
                    SET status = ?, format = ?, published_date = ?, notes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (status, fmt, pub_date, notes, updated_at, book_id)
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO books (
                        reader_id, title, author, status, format, 
                        published_date, notes, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (1, title, author, status, fmt, pub_date, notes, created_at, updated_at)
                )
            books_imported += 1

    conn.commit()
    conn.close()
    return books_imported

if __name__ == "__main__":
    init_db()
    count = import_books()
    print(f"Successfully imported {count} books into {DB_PATH}")
