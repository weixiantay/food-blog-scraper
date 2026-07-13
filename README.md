# food-blog-scraper

Minimal food places repository POC.

## What it does

- Crawls SoloFoodReviews archive/pagination pages from `solofoodreviews-links.md`.
- Extracts post-level place data into SQLite.
- Serves a minimal Flask frontend.
- Supports filtering by rating, including 5-star entries.

## Run locally

1. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

2. Start the app:

   ```bash
   python app.py
   ```

3. Open `http://127.0.0.1:5000`.

## Notes

- Data is stored in `data.sqlite3` next to the app files.
- The first implementation targets `solofoodreviews.blogspot.com` only.
- Crawling is idempotent by `source_url`.
- Crawl runs now record attempted archive seeds, discovered posts, and saved rows in SQLite.
# food-blog-scraper