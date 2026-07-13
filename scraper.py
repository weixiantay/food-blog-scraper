from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from storage import finish_crawl_run, init_db, record_crawl_source, start_crawl_run, upsert_place


BASE_URL = "https://solofoodreviews.blogspot.com/"
INVENTORY_PATH = Path(__file__).with_name("solofoodreviews-links.md")
ARCHIVE_SECTION_HEADER = "## Archives / Pagination"
ARCHIVE_SEEDS = [BASE_URL + "2026/"]

POST_URL_RE = re.compile(r"^https://solofoodreviews\.blogspot\.com/\d{4}/\d{2}/.+\.html$")
MAP_RE = re.compile(r"https?://maps\.app\.goo\.gl/\S+", re.IGNORECASE)
ASCII_RATING_RE = re.compile(r"\b([1-5](?:\.0)?)\s*(?:/\s*5|stars?|star)\b", re.IGNORECASE)
UNICODE_STAR_RE = re.compile(r"Review Rating:\s*([⭐★☆\s]+)(?:\s*\(([^)]+)\))?", re.IGNORECASE)


@dataclass
class PostCandidate:
    source_page: str
    source_url: str


def fetch(url: str) -> BeautifulSoup:
    response = requests.get(url, timeout=30, headers={"User-Agent": "food-blog-scraper/0.1"})
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")


def load_archive_seeds() -> list[str]:
    if INVENTORY_PATH.exists():
        seeds: list[str] = []
        in_archive_section = False
        for raw_line in INVENTORY_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line == ARCHIVE_SECTION_HEADER:
                in_archive_section = True
                continue
            if in_archive_section and line.startswith("## "):
                break
            if in_archive_section and line.startswith("- http"):
                seeds.append(line[2:].strip())
        if seeds:
            return seeds
    return ARCHIVE_SEEDS


def extract_rating(body_text: str) -> tuple[float | None, str | None]:
    unicode_match = UNICODE_STAR_RE.search(body_text)
    if unicode_match:
        stars = unicode_match.group(1)
        rating = float(stars.count("⭐") + stars.count("★"))
        label = unicode_match.group(2).strip() if unicode_match.group(2) else None
        return rating, label

    ascii_match = ASCII_RATING_RE.search(body_text)
    if ascii_match:
        return float(ascii_match.group(1)), None

    label_match = re.search(r"\b(Highly Recommended|Recommended|Average|Below Average|Not Recommended)\b", body_text, re.IGNORECASE)
    if label_match:
        label = label_match.group(1).lower()
        mapping = {
            "highly recommended": 5.0,
            "recommended": 4.0,
            "average": 3.0,
            "below average": 2.0,
            "not recommended": 1.0,
        }
        return mapping.get(label), label_match.group(1)

    return None, None


def discover_post_links(page_url: str) -> list[PostCandidate]:
    soup = fetch(page_url)
    candidates: list[PostCandidate] = []
    seen: set[str] = set()
    for anchor in soup.select("a[href]"):
        href = anchor.get("href", "").strip()
        if not href:
            continue
        absolute = urljoin(page_url, href)
        if POST_URL_RE.match(absolute) and absolute not in seen:
            seen.add(absolute)
            candidates.append(PostCandidate(source_page=page_url, source_url=absolute))
    return candidates


def parse_post(candidate: PostCandidate) -> dict[str, object]:
    soup = fetch(candidate.source_url)
    title_node = soup.select_one("h3.post-title")
    body_node = soup.select_one("div.post-body")
    title = title_node.get_text(" ", strip=True) if title_node else None
    body_text = body_node.get_text("\n", strip=True) if body_node else soup.get_text("\n", strip=True)
    map_match = MAP_RE.search(body_text) or MAP_RE.search(soup.decode())
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]

    location = None
    for index, line in enumerate(lines):
        lowered = line.lower()
        if lowered in {"address:", "location:", "address", "location"} and index + 1 < len(lines):
            location = lines[index + 1][:255]
            break
        if lowered.startswith("address:") or lowered.startswith("location:"):
            location = line.split(":", 1)[1].strip()[:255]
            break
    if location is None:
        for line in lines:
            if any(keyword in line.lower() for keyword in ("johor", "malaysia", "singapore", "address", "location")):
                location = line[:255]
                break

    rating, rating_label = extract_rating(body_text)

    excerpt = " ".join(lines[:6])[:500] if lines else None

    place_name = title
    if title and title.startswith("A Solo Singaporean's Guide to JB Foods (And More!):"):
        place_name = title.split(":", 1)[1].strip()
    elif title and "-" in title:
        place_name = title.split("-")[0].strip()

    return {
        "source_url": candidate.source_url,
        "post_title": title,
        "place_name": place_name,
        "location": location,
        "google_link": map_match.group(0) if map_match else None,
        "rating": rating,
        "published_at": None,
        "excerpt": excerpt,
        "source_page": candidate.source_page,
        "raw_json": json.dumps({"text": body_text[:20000], "rating_label": rating_label}, ensure_ascii=False),
    }


def crawl_site(seed_pages: Iterable[str] | None = None) -> dict[str, int | str]:
    init_db()
    pages = list(seed_pages or load_archive_seeds())
    run_id = start_crawl_run(BASE_URL, len(pages))
    saved = 0
    discovered_posts = 0
    attempted_seeds = 0
    failed_seeds = 0
    seen_posts: set[str] = set()

    for page_url in pages:
        attempted_seeds += 1
        try:
            candidates = discover_post_links(page_url)
            discovered_posts += len(candidates)
            record_crawl_source(run_id, page_url, "ok", discovered_posts=len(candidates))
            for candidate in candidates:
                if candidate.source_url in seen_posts:
                    continue
                seen_posts.add(candidate.source_url)
                place = parse_post(candidate)
                upsert_place(place)
                saved += 1
        except requests.RequestException:
            failed_seeds += 1
            record_crawl_source(run_id, page_url, "failed", error="request_exception")
            continue

    finish_crawl_run(
        run_id,
        attempted_seeds=attempted_seeds,
        failed_seeds=failed_seeds,
        discovered_posts=discovered_posts,
        saved_rows=saved,
    )
    return {
        "run_id": run_id,
        "attempted_seeds": attempted_seeds,
        "failed_seeds": failed_seeds,
        "discovered_posts": discovered_posts,
        "saved_rows": saved,
    }
