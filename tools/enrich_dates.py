import csv
import urllib.request
import urllib.parse
import json
import os
import shutil
import sys

# Set output encoding to UTF-8 to avoid UnicodeEncodeError in console
sys.stdout.reconfigure(encoding='utf-8')

CSV_PATH = "../exports/amazon_reading_list.csv"
BACKUP_PATH = "../exports/amazon_reading_list_backup.csv"
API_KEY = os.environ.get("GOOGLE_BOOKS_API_KEY")
ENDPOINT = "https://www.googleapis.com/books/v1/volumes"

def normalize_date(date_str):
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
    # Use + to separate query terms and avoid any literal spaces in the URL
    query = f"intitle:{urllib.parse.quote(title)}+inauthor:{urllib.parse.quote(author)}"
    url = f"{ENDPOINT}?q={query}&printType=books&maxResults=1"
    if API_KEY:
        url += f"&key={urllib.parse.quote(API_KEY)}"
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

def main():
    if not os.path.exists(CSV_PATH):
        print(f"File {CSV_PATH} not found.")
        return

    # Create backup
    shutil.copy2(CSV_PATH, BACKUP_PATH)
    print(f"Backup created at {BACKUP_PATH}")

    books = []
    with open(CSV_PATH, mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            books.append(row)

    print(f"Enriching {len(books)} books...")
    
    updated_rows = []
    for i, book in enumerate(books):
        title = book.get('Title', '')
        author = book.get('Author', '')
        print(f"[{i+1}/{len(books)}] Looking up: {title} by {author}...", end=" ")
        
        new_date = get_publish_date(title, author)
        if new_date:
            print(f"Found: {new_date}")
            book['Publishing Date'] = new_date
        else:
            print("Not found.")
        
        updated_rows.append(book)

    with open(CSV_PATH, mode='w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=books[0].keys())
        writer.writeheader()
        writer.writerows(updated_rows)

    print("Successfully updated CSV.")

if __name__ == "__main__":
    main()
