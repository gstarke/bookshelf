#!/usr/bin/env python3
"""Script to import Goodreads library export CSV into the books database."""

import csv
import os
import urllib.request
import urllib.parse
import json
import sys
import ssl
import time
import argparse
from datetime import datetime

# Add parent directory to path for server import
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from server import connect, DB_PATH

CSV_PATH = "../exports/goodreads_library_export.csv"

# Note: init_db is no longer needed as server.connect() handles schema creation.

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
        # Create an unverified context to bypass SSL certificate verification errors
        context = ssl._create_unverified_context()
        with urllib.request.urlopen(url, context=context) as response:
            data = json.loads(response.read().decode('utf-8'))
            if "items" in data and data["items"]:
                published_date = data["items"][0].get("volumeInfo", {}).get("publishedDate")
                if published_date:
                    return normalize_date(published_date)
    except Exception as e:
        print(f"Error fetching {title}: {e}")
    return None

def import_books(csv_path=CSV_PATH, limit=75, sleep_time=60):
    """Import books from Goodreads CSV to the SQLite database with API rate limiting."""
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return 0

    conn = connect()
    cursor = conn.cursor()

    status_map = {
        'read': 'finished',
        'currently-reading': 'reading',
        'to-read': 'want'
    }

    books_imported = 0
    api_calls_made = 0

    with open(csv_path, mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            title = row.get('Title', '').strip()
            author = row.get('Author', '').strip()
            if not title or not author:
                continue

            status = status_map.get(row.get('Exclusive Shelf', '').strip(), 'want')
            fmt = row.get('Binding', '').strip()
            
            # API Rate Limiting
            if api_calls_made > 0 and api_calls_made % limit == 0:
                print(f"\nRate limit reached ({limit} calls). Sleeping for {sleep_time} seconds...")
                time.sleep(sleep_time)

            print(f"Looking up date for: {title} by {author}...", end=" ")
            pub_date = get_publish_date(title, author)
            api_calls_made += 1
            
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
    parser = argparse.ArgumentParser(description="Import Goodreads library with API rate limiting.")
    parser.add_argument("--limit", type=int, default=75, help="Number of API calls before sleeping (default: 75)")
    parser.add_argument("--sleep", type=int, default=60, help="Seconds to sleep when limit is reached (default: 60)")
    parser.add_argument("--csv", type=str, default=CSV_PATH, help="Path to the Goodreads CSV file")
    args = parser.parse_args()

    count = import_books(csv_path=args.csv, limit=args.limit, sleep_time=args.sleep)
    print(f"Successfully imported {count} books into {DB_PATH}")
