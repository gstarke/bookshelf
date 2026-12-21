# Bookshelf

Bookshelf is a simple, local web application designed to help you keep track of your personal reading list. It allows you to manage books you want to read, books you are currently reading, and books you have finished.

## Features

- **Reading List Management**: Add, edit, and remove books from your collection.
- **Status Tracking**: Organize books into three categories: `Want to read`, `Reading`, and `Finished`.
- **Progress Tracking**: Keep track of your progress in a book using either a percentage or page numbers.
- **Detailed Metadata**: Store book titles, authors, publication dates, formats, and personal notes.
- **Multi-User Support**: Secure authentication via Google OAuth 2.0, ensuring each user has their own private bookshelf.
- **Search & Filter**: Quickly find books using the search bar or filter by reading status.

## Technology Stack

- **Backend**: Python 3 with [Flask](https://flask.palletsprojects.com/)
- **Database**: SQLite
- **Frontend**: Vanilla JavaScript, HTML5, and CSS3
- **Authentication**: Google OAuth 2.0

## Getting Started

### Prerequisites

Ensure you have Python 3 installed. You will also need the following Python packages:
- `flask`
- `google-auth-oauthlib`

You can install them via pip:
```bash
pip install flask google-auth-oauthlib
```

### Configuration

The application requires several environment variables for authentication and server configuration. You can set these manually or use the provided `env.sh` script (on Unix-like systems).

Required variables:
- `GOOGLE_CLIENT_ID`: Your Google OAuth 2.0 Client ID.
- `GOOGLE_CLIENT_SECRET`: Your Google OAuth 2.0 Client Secret.
- `FLASK_SECRET_KEY`: A secret key used by Flask for session signing.

Optional variables:
- `HOST`: The host address to bind to (default: `127.0.0.1`).
- `PORT`: The port to run the server on (default: `8765`).
- `SSL_CERT_FILE`: Path to your SSL certificate file for HTTPS.
- `SSL_KEY_FILE`: Path to your SSL key file for HTTPS.

If using `env.sh`, source it before running the server:
```bash
source env.sh
```

### Running the Application

Once configured, start the server by running:
```bash
python server.py
```
The application will be available at `https://<HOST>:<PORT>`.

## Project Structure

- `server.py`: The main backend application, handling the API, database connections, and OAuth flow.
- `static/`: Contains the frontend assets:
  - `index.html`: The main entry point.
  - `app.js`: Frontend logic and API integration.
  - `styles.css`: Application styling.
- `data/`: Folder where the SQLite database (`books.db`) is stored.
- `env.sh`: Helper script for loading environment variables.
