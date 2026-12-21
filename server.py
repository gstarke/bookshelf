#!/usr/bin/env python3
"""Local reading list. Run: python3 server.py"""

import os
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA = ROOT / "data"
DB_PATH = DATA / "books.db"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", 8765))
STATUSES = ("want", "reading", "finished")
MAX_BODY = 1_000_000

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
}


def connect():
    DATA.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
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
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS readers (
            id INTEGER PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            date_added TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )
        """
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(books)")}
    if "format" not in columns:
        conn.execute("ALTER TABLE books ADD COLUMN format TEXT NOT NULL DEFAULT ''")
    if "published_date" not in columns:
        conn.execute("ALTER TABLE books ADD COLUMN published_date TEXT NOT NULL DEFAULT 'Unknown'")
    if "progress_value" not in columns:
        conn.execute("ALTER TABLE books ADD COLUMN progress_value INTEGER NOT NULL DEFAULT 0")
    if "progress_type" not in columns:
        conn.execute("ALTER TABLE books ADD COLUMN progress_type TEXT NOT NULL DEFAULT 'percent' CHECK (progress_type IN ('percent', 'page'))")
    if "reader_id" not in columns:
        conn.execute("ALTER TABLE books ADD COLUMN reader_id INTEGER REFERENCES readers(id)")
    conn.commit()
    return conn


def book_from_row(row):
    return {
        "id": row["id"],
        "reader_id": row["reader_id"],
        "title": row["title"],
        "author": row["author"],
        "status": row["status"],
        "format": row["format"],
        "published_date": row["published_date"],
        "progress_value": row["progress_value"],
        "progress_type": row["progress_type"],
        "notes": row["notes"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def clean_text(value, limit):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("expected text")
    text = value.strip()
    if len(text) > limit:
        raise ValueError("text is too long")
    return text


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("%s %s" % (self.address_string(), fmt % args))

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/books":
            self.list_books()
            return
        self.serve_static(path)

    def do_POST(self):
        if urlparse(self.path).path != "/api/books":
            self.send_error_json(404, "Not found")
            return
        try:
            payload = self.read_json()
            title = clean_text(payload.get("title"), 300)
            author = clean_text(payload.get("author"), 200)
            published_date = clean_text(payload.get("published_date"), 100)
            notes = clean_text(payload.get("notes", ""), 5000)
            book_format = clean_text(payload.get("format", ""), 80)
            status = payload.get("status", "want")
            reader_id = payload.get("reader_id")
            if not title:
                raise ValueError("title is required")
            if not author:
                raise ValueError("author is required")
            if not published_date:
                raise ValueError("published_date is required")
            if status not in STATUSES:
                raise ValueError("invalid status")
        except ValueError as exc:
            self.send_error_json(400, str(exc))
            return
        except json.JSONDecodeError:
            self.send_error_json(400, "invalid JSON")
            return

        with connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO books (reader_id, title, author, status, format, published_date, progress_value, progress_type, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (reader_id, title, author, status, book_format, published_date, int(payload.get("progress_value", 0)), payload.get("progress_type", "percent"), notes),
            )
            row = conn.execute(
                "SELECT * FROM books WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        self.send_json(201, book_from_row(row))

    def do_PATCH(self):
        book_id = self.book_id()
        if book_id is None:
            self.send_error_json(404, "Not found")
            return
        try:
            payload = self.read_json()
        except json.JSONDecodeError:
            self.send_error_json(400, "invalid JSON")
            return
        if not isinstance(payload, dict) or not payload:
            self.send_error_json(400, "nothing to update")
            return

        fields = []
        values = []
        try:
            if "title" in payload:
                title = clean_text(payload.get("title"), 300)
                if not title:
                    raise ValueError("title is required")
                fields.append("title = ?")
                values.append(title)
            if "author" in payload:
                fields.append("author = ?")
                values.append(clean_text(payload.get("author"), 200))
            if "notes" in payload:
                fields.append("notes = ?")
                values.append(clean_text(payload.get("notes"), 5000))
            if "format" in payload:
                fields.append("format = ?")
                values.append(clean_text(payload.get("format"), 80))
            if "published_date" in payload:
                fields.append("published_date = ?")
                values.append(clean_text(payload.get("published_date"), 100))
            if "reader_id" in payload:
                fields.append("reader_id = ?")
                values.append(payload.get("reader_id"))
            if "progress_value" in payload:
                fields.append("progress_value = ?")
                values.append(int(payload.get("progress_value", 0)))
            if "progress_type" in payload:
                p_type = payload.get("progress_type")
                if p_type not in ("percent", "page"):
                    raise ValueError("invalid progress type")
                fields.append("progress_type = ?")
                values.append(p_type)
            if "status" in payload:
                status = payload.get("status")
                if status not in STATUSES:
                    raise ValueError("invalid status")
                fields.append("status = ?")
                values.append(status)
        except ValueError as exc:
            self.send_error_json(400, str(exc))
            return

        unknown = set(payload) - {"title", "author", "notes", "status", "format", "published_date", "progress_value", "progress_type", "reader_id"}
        if unknown or not fields:
            self.send_error_json(400, "nothing to update")
            return

        fields.append("updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')")
        values.append(book_id)
        with connect() as conn:
            cur = conn.execute(
                f"UPDATE books SET {', '.join(fields)} WHERE id = ?",
                values,
            )
            if cur.rowcount == 0:
                self.send_error_json(404, "Book not found")
                return
            row = conn.execute(
                "SELECT * FROM books WHERE id = ?", (book_id,)
            ).fetchone()
        self.send_json(200, book_from_row(row))

    def do_DELETE(self):
        book_id = self.book_id()
        if book_id is None:
            self.send_error_json(404, "Not found")
            return
        with connect() as conn:
            cur = conn.execute("DELETE FROM books WHERE id = ?", (book_id,))
        if cur.rowcount == 0:
            self.send_error_json(404, "Book not found")
            return
        self.send_json(200, {"ok": True})

    def book_id(self):
        parts = [part for part in urlparse(self.path).path.split("/") if part]
        if len(parts) != 3 or parts[0] != "api" or parts[1] != "books":
            return None
        if not parts[2].isdigit():
            return None
        return int(parts[2])

    def list_books(self):
        with connect() as conn:
            rows = conn.execute(
                "SELECT * FROM books ORDER BY created_at DESC, id DESC"
            ).fetchall()
        self.send_json(200, [book_from_row(row) for row in rows])

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length < 0 or length > MAX_BODY:
            raise ValueError("body is too large")
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("expected an object")
        return data

    def serve_static(self, path):
        rel = path.lstrip("/") or "index.html"
        if rel.endswith("/"):
            rel += "index.html"
        candidate = (STATIC / rel).resolve()
        static_root = STATIC.resolve()
        if static_root not in candidate.parents and candidate != static_root:
            self.send_error_json(404, "Not found")
            return
        if not candidate.is_file():
            self.send_error_json(404, "Not found")
            return
        body = candidate.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(candidate.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, proxy-revalidate")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, code, message):
        self.send_json(code, {"error": message})


def main():
    connect().close()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Bookshelf is running at http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
