#!/usr/bin/env python3
"""Local reading list. Run: python3 server.py"""

import os
import secrets
import sqlite3
import urllib.request
import json
import ssl
from pathlib import Path
from flask import Flask, request, redirect, session, jsonify, send_from_directory, abort
from google_auth_oauthlib.flow import Flow
from werkzeug.middleware.proxy_fix import ProxyFix

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA = ROOT / "data"
DB_PATH = DATA / "books.db"

# Configuration from environment variables
PROTOCOL = "https"
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET")
GOOGLE_BOOKS_API_KEY = os.environ.get("GOOGLE_BOOKS_API_KEY")
# Set on Railway, whose edge terminates HTTPS and forwards plain HTTP to the app.
PUBLIC_DOMAIN = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
HOST = os.environ.get("HOST", "0.0.0.0" if PUBLIC_DOMAIN else "127.0.0.1")
PORT = int(os.environ.get("PORT", 8765))
ORIGIN = f"{PROTOCOL}://{PUBLIC_DOMAIN or f'{HOST}:{PORT}'}"
GOOGLE_REDIRECT_URI = f"{ORIGIN}/auth/callback"
FACEBOOK_CLIENT_ID = os.environ.get("FACEBOOK_CLIENT_ID")
FACEBOOK_CLIENT_SECRET = os.environ.get("FACEBOOK_CLIENT_SECRET")
FACEBOOK_REDIRECT_URI = f"{ORIGIN}/auth/facebook/callback"

app = Flask(__name__)
# The fallback in this repository is public, so never use it on a public domain.
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or (
    secrets.token_hex(32) if PUBLIC_DOMAIN else "super-secret-key-change-me"
)
app.config.update(
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(PUBLIC_DOMAIN),
)
if PUBLIC_DOMAIN:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

STATUSES = ("want", "reading", "finished")

def connect():
    DATA.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS readers (
            id INTEGER PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            date_added TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )
        """
    )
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
    
    reader_columns = {row[1] for row in conn.execute("PRAGMA table_info(readers)")}
    if "facebook_id" not in reader_columns:
        conn.execute("ALTER TABLE readers ADD COLUMN facebook_id TEXT")
    if "facebook_access_token" not in reader_columns:
        conn.execute("ALTER TABLE readers ADD COLUMN facebook_access_token TEXT")
    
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

def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_email" not in session:
            return jsonify({"error": "Authentication required"}), 401
        return f(*args, **kwargs)
    return decorated_function

def get_reader_id():
    email = session.get("user_email")
    with connect() as conn:
        row = conn.execute("SELECT id FROM readers WHERE email = ?", (email,)).fetchone()
        return row["id"] if row else None

@app.route("/api/books/search")
@login_required
def search_google_books():
    query = request.args.get("q")
    if not query:
        return jsonify({"error": "Query parameter 'q' is required"}), 400
    
    # Google Books API endpoint
    url = f"https://www.googleapis.com/books/v1/volumes?q={urllib.request.quote(query)}"
    if GOOGLE_BOOKS_API_KEY:
        url += f"&key={urllib.request.quote(GOOGLE_BOOKS_API_KEY)}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        context = ssl._create_unverified_context()
        with urllib.request.urlopen(req, context=context) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return jsonify({"error": f"Google Books API HTTP error: {e.code} {e.reason}"}), 500
    except urllib.error.URLError as e:
        return jsonify({"error": f"Google Books API network error: {e.reason}"}), 500
    except Exception as e:
        return jsonify({"error": f"Google Books API unexpected error ({type(e).__name__}): {str(e)}"}), 500
    
    results = []
    for item in data.get("items", []):
        info = item.get("volumeInfo", {})
        # Extract authors (Google Books API returns a list)
        authors = info.get("authors", [])
        author_name = ", ".join(authors) if authors else "Unknown Author"
        
        # Extract published date (format varies, but we try to get it)
        published_date = info.get("publishedDate", "Unknown")
        
        results.append({
            "google_id": item.get("id"),
            "title": info.get("title", "Unknown Title"),
            "author": author_name,
            "published_date": published_date,
            "description": info.get("description", ""),
            "preview_link": info.get("previewLink", ""),
        })
    
    return jsonify(results)

@app.route("/")
def index():
    return send_from_directory(STATIC, "index.html")

@app.route("/<path:path>")
def serve_static(path):
    return send_from_directory(STATIC, path)

@app.route("/login")
def login():
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        return "Google Client ID and Secret are not configured", 500
    
    flow = Flow.from_client_config(
        {"web": {"client_id": GOOGLE_CLIENT_ID, "client_secret": GOOGLE_CLIENT_SECRET, "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token"}},
        scopes=["openid", "https://www.googleapis.com/auth/userinfo.email"],
        redirect_uri=GOOGLE_REDIRECT_URI
    )
    auth_url, state = flow.authorization_url(prompt="consent")
    session["oauth_state"] = state
    session["code_verifier"] = flow.code_verifier
    return redirect(auth_url)

@app.route("/auth/callback")
def auth_callback():
    state = session.get("oauth_state")
    if not state:
        return "Missing state", 400
    
    flow = Flow.from_client_config(
        {"web": {"client_id": GOOGLE_CLIENT_ID, "client_secret": GOOGLE_CLIENT_SECRET, "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token"}},
        scopes=["openid", "https://www.googleapis.com/auth/userinfo.email"],
        redirect_uri=GOOGLE_REDIRECT_URI
    )
    flow._state = state
    verifier = session.get("code_verifier")
    token = flow.fetch_token(authorization_response=request.url, code_verifier=verifier)
    
    from google.oauth2 import id_token as google_id_token
    from google.auth.transport import requests as google_requests
    
    try:
        id_info = google_id_token.verify_oauth2_token(
            token.get("id_token"),
            google_requests.Request(),
            GOOGLE_CLIENT_ID
        )
        email = id_info.get("email")
    except Exception as e:
        return f"Token verification failed: {str(e)}", 400

    if not email:
        return "Email not found in user info", 400

    with connect() as conn:
        row = conn.execute("SELECT id FROM readers WHERE email = ?", (email,)).fetchone()
        if not row:
            conn.execute("INSERT INTO readers (email) VALUES (?)", (email,))
            conn.commit()
    
    session["user_email"] = email
    return redirect("/")

@app.route("/login/facebook")
@login_required
def login_facebook():
    if not FACEBOOK_CLIENT_ID or not FACEBOOK_CLIENT_SECRET:
        return "Facebook Client ID and Secret are not configured", 500
    
    # Scope for posting updates and basic profile
    # Note: 'publish_actions' is deprecated. Use 'pages_manage_posts' for pages 
    # or just 'public_profile' for basic info. 
    # For a simple 'post update' feature, we'll assume the app has the necessary 
    # permissions granted in the FB App Dashboard.
    scopes = "public_profile,email"
    url = (
        f"https://www.facebook.com/v12.0/dialog/oauth?"
        f"client_id={FACEBOOK_CLIENT_ID}&"
        f"redirect_uri={FACEBOOK_REDIRECT_URI}&"
        f"scope={scopes}&"
        f"response_type=code"
    )
    return redirect(url)

@app.route("/auth/facebook/callback")
@login_required
def auth_facebook_callback():
    code = request.args.get("code")
    if not code:
        return "Missing code", 400
    
    try:
        # Exchange code for access token
        token_url = "https://graph.facebook.com/v12.0/oauth/access_token"
        params = {
            "client_id": FACEBOOK_CLIENT_ID,
            "client_secret": FACEBOOK_CLIENT_SECRET,
            "redirect_uri": FACEBOOK_REDIRECT_URI,
            "code": code,
        }
        query = urllib.request.urlencode(params)
        with urllib.request.urlopen(f"{token_url}?{query}") as response:
            token_data = json.loads(response.read().decode("utf-8"))
        
        access_token = token_data.get("access_token")
        if not access_token:
            return "Failed to obtain access token", 400
        
        # Get Facebook User ID
        me_url = f"https://graph.facebook.com/me?fields=id&access_token={access_token}"
        with urllib.request.urlopen(me_url) as response:
            me_data = json.loads(response.read().decode("utf-8"))
        
        fb_id = me_data.get("id")
        if not fb_id:
            return "Failed to obtain Facebook ID", 400
        
        # Update the readers table
        reader_id = get_reader_id()
        with connect() as conn:
            conn.execute(
                "UPDATE readers SET facebook_id = ?, facebook_access_token = ? WHERE id = ?",
                (fb_id, access_token, reader_id)
            )
            conn.commit()
            
    except Exception as e:
        return f"Facebook authentication failed: {str(e)}", 500
    
    return redirect("/")

@app.route("/logout")
def logout():
    session.pop("user_email", None)
    return redirect("/")

@app.route("/api/user/facebook-status")
@login_required
def facebook_status():
    reader_id = get_reader_id()
    if not reader_id:
        return jsonify({"error": "User not found"}), 404
    with connect() as conn:
        row = conn.execute("SELECT facebook_id FROM readers WHERE id = ?", (reader_id,)).fetchone()
    return jsonify({"connected": bool(row["facebook_id"]) if row else False})

@app.route("/api/books", methods=["GET"])
@login_required
def list_books():
    reader_id = get_reader_id()
    if not reader_id:
        return jsonify({"error": "User not found"}), 404
    with connect() as conn:
        rows = conn.execute("SELECT * FROM books WHERE reader_id = ? ORDER BY created_at DESC, id DESC", (reader_id,)).fetchall()
    return jsonify([book_from_row(row) for row in rows])

@app.route("/api/books", methods=["POST"])
@login_required
def create_book():
    reader_id = get_reader_id()
    if not reader_id:
        return jsonify({"error": "User not found"}), 404
        
    payload = request.json or {}
    try:
        title = clean_text(payload.get("title"), 300)
        author = clean_text(payload.get("author"), 200)
        published_date = clean_text(payload.get("published_date"), 100)
        notes = clean_text(payload.get("notes", ""), 5000)
        book_format = clean_text(payload.get("format", ""), 80)
        status = payload.get("status", "want")
        if not title:
            raise ValueError("title is required")
        if not author:
            raise ValueError("author is required")
        if not published_date:
            raise ValueError("published_date is required")
        if status not in STATUSES:
            raise ValueError("invalid status")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO books (reader_id, title, author, status, format, published_date, progress_value, progress_type, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (reader_id, title, author, status, book_format, published_date, int(payload.get("progress_value", 0)), payload.get("progress_type", "percent"), notes),
        )
        row = conn.execute("SELECT * FROM books WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(book_from_row(row)), 201

@app.route("/api/books/<int:book_id>", methods=["PATCH"])
@login_required
def update_book(book_id):
    reader_id = get_reader_id()
    if not reader_id:
        return jsonify({"error": "User not found"}), 404
        
    payload = request.json or {}
    if not payload:
        return jsonify({"error": "nothing to update"}), 400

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
        return jsonify({"error": str(exc)}), 400

    unknown = set(payload) - {"title", "author", "notes", "status", "format", "published_date", "progress_value", "progress_type"}
    if unknown or not fields:
        return jsonify({"error": "nothing to update"}), 400

    fields.append("updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')")
    values.append(book_id)
    # Ensure the user owns the book they are updating
    with connect() as conn:
        cur = conn.execute(f"UPDATE books SET {', '.join(fields)} WHERE id = ? AND reader_id = ?", values + [reader_id])
        if cur.rowcount == 0:
            return jsonify({"error": "Book not found or access denied"}), 404
        row = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    return jsonify(book_from_row(row))

@app.route("/api/books/<int:book_id>", methods=["DELETE"])
@login_required
def delete_book(book_id):
    reader_id = get_reader_id()
    if not reader_id:
        return jsonify({"error": "User not found"}), 404
        
    with connect() as conn:
        cur = conn.execute("DELETE FROM books WHERE id = ? AND reader_id = ?", (book_id, reader_id))
    if cur.rowcount == 0:
        return jsonify({"error": "Book not found or access denied"}), 404
    return jsonify({"ok": True})

if __name__ == "__main__":
    connect().close()
    if PUBLIC_DOMAIN:
        # No TLS here, and no debugger: it allows running code from the browser.
        app.run(host=HOST, port=PORT, debug=False)
    else:
        cert_file = os.environ.get("SSL_CERT_FILE")
        key_file = os.environ.get("SSL_KEY_FILE")
        ssl_context = (cert_file, key_file) if cert_file and key_file else "adhoc"
        app.run(host=HOST, port=PORT, debug=True, ssl_context=ssl_context)
