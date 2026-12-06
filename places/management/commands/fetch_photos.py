import html
import re
import time
from urllib.parse import quote

import requests
from django.core.management.base import BaseCommand, CommandError

from places.models import Place

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"

HEADERS = {
    "User-Agent": "WanderIndia/1.0 (college project)"
}

MAX_PHOTOS = 8
PAUSE_SECONDS = 2.5
MAX_RETRIES = 5

# Exclude unrelated subjects from ordinary attraction galleries.
UNWANTED_TERMS = (
    "pistol", "rifle", "firearm", "weapon", "ammunition",
    "semnopithecus", "langur", "monkey", "wildlife",
    "butterfly", "insect", "snake",
)


def api_get(url, params):
    for attempt in range(MAX_RETRIES):
        response = requests.get(
            url,
            params=params,
            headers=HEADERS,
            timeout=30,
        )

        if response.status_code == 429 or response.status_code in (500, 502, 503, 504):
            if attempt == MAX_RETRIES - 1:
                response.raise_for_status()

            retry_after = response.headers.get("Retry-After")
            try:
                wait = max(5, int(retry_after)) if retry_after else 5 * (2 ** attempt)
            except ValueError:
                wait = 5 * (2 ** attempt)

            print(f"Wikimedia rate limit/server response. Waiting {wait}s...")
            time.sleep(wait)
            continue

        response.raise_for_status()
        return response.json()

    raise requests.RequestException("Wikimedia request retries exhausted.")


def clean_html(value):
    if not value:
        return "Unknown"

    value = html.unescape(value)
    value = re.sub(r"<[^>]+>", " ", value)
    return " ".join(value.split())


def get_commons_category(wikidata_id):
    data = api_get(
        WIKIDATA_API,
        {
            "action": "wbgetentities",
            "ids": wikidata_id,
            "props": "claims",
            "format": "json",
        },
    )

    entity = data.get("entities", {}).get(wikidata_id, {})
    claims = entity.get("claims", {})
    category_claims = claims.get("P373", [])

    if category_claims:
        return category_claims[0].get(
            "mainsnak", {}
        ).get("datavalue", {}).get("value")

    return None


def unwanted_title(title):
    title = title.lower()
    return any(term in title for term in UNWANTED_TERMS)


def relevant_title(title, place_name):
    title_words = set(re.findall(r"[a-z0-9]+", title.lower()))
    name_words = [
        word for word in re.findall(r"[a-z0-9]+", place_name.lower())
        if len(word) > 1
        and word not in {"the", "of", "and", "at", "in", "shri", "sri"}
    ]

    if not name_words:
        return False

    matches = sum(word in title_words for word in name_words)

    if len(name_words) == 1:
        return matches == 1

    return matches >= max(2, len(name_words) * 0.75)


def make_photo(page, info):
    title = page.get("title", "")
    metadata = info.get("extmetadata", {})

    file_page = (
        "https://commons.wikimedia.org/wiki/"
        + quote(title.replace(" ", "_"), safe="():,'")
    )

    return {
        "title": title.removeprefix("File:"),
        "url": info.get("thumburl") or info.get("url"),
        "creator": clean_html(metadata.get("Artist", {}).get("value")),
        "license": clean_html(
            metadata.get("LicenseShortName", {}).get("value")
        ),
        "license_url": metadata.get("LicenseUrl", {}).get("value", ""),
        "source_url": file_page,
    }


def extract_photos(pages, place, strict_match=False):
    photos = []

    for page in pages.values():
        title = page.get("title", "")

        if unwanted_title(title):
            continue

        if strict_match and not relevant_title(title, place.name):
            continue

        image_info = page.get("imageinfo", [])
        if not image_info:
            continue

        info = image_info[0]

        if info.get("mime") not in (
            "image/jpeg", "image/png", "image/webp"
        ):
            continue

        photo = make_photo(page, info)

        if photo["url"]:
            photos.append(photo)

        if len(photos) >= MAX_PHOTOS:
            break

    return photos


def fetch_commons_photos(category, place):
    data = api_get(
        COMMONS_API,
        {
            "action": "query",
            "generator": "categorymembers",
            "gcmtitle": f"Category:{category}",
            "gcmtype": "file",
            "gcmlimit": 50,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|mime",
            "iiurlwidth": 900,
            "format": "json",
        },
    )

    pages = data.get("query", {}).get("pages", {})
    return extract_photos(pages, place)


def search_commons_photos(place):
    query = f'intitle:"{place.name}" "{place.destination.name}"'

    data = api_get(
        COMMONS_API,
        {
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrnamespace": 6,
            "gsrlimit": 50,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|mime",
            "iiurlwidth": 900,
            "format": "json",
        },
    )

    pages = data.get("query", {}).get("pages", {})
    return extract_photos(pages, place, strict_match=True)


def fetch_place_photos(place):
    category = None
    photos = []

    if place.wikidata:
        category = get_commons_category(place.wikidata)

    if category:
        photos = fetch_commons_photos(category, place)

    if not photos:
        photos = search_commons_photos(place)

    return photos, category


class Command(BaseCommand):
    help = "Fetch relevant real photos from Wikimedia Commons."

    def add_arguments(self, parser):
        parser.add_argument("--place-id", type=int)
        parser.add_argument("--destination", type=str)
        parser.add_argument("--all", action="store_true")
        parser.add_argument("--limit", type=int)
        parser.add_argument("--offset", type=int, default=0)

    def handle(self, *args, **options):
        selected = sum([
            options["place_id"] is not None,
            bool(options["destination"]),
            options["all"],
        ])

        if selected != 1:
            raise CommandError(
                "Choose exactly one: --place-id, --destination SLUG, or --all."
            )

        if options["place_id"] is not None:
            places = Place.objects.filter(pk=options["place_id"])
        elif options["destination"]:
            places = Place.objects.filter(
                destination__slug=options["destination"]
            )
        else:
            places = Place.objects.all()

        places = places.select_related("destination").order_by(
            "destination__name", "id"
        )

        if options["offset"] < 0:
            raise CommandError("--offset cannot be negative.")

        if options["limit"] is not None and options["limit"] < 1:
            raise CommandError("--limit must be at least 1.")

        start = options["offset"]
        if options["limit"] is not None:
            places = places[start:start + options["limit"]]
        elif start:
            places = places[start:]

        total = places.count()

        if total == 0:
            raise CommandError("No matching places found.")

        self.stdout.write(f"Starting photo fetch for {total} places.")

        processed = 0
        saved_places = 0
        saved_photos = 0
        skipped = 0
        failed = 0

        for place in places:
            processed += 1

            # Never fetch more photos if a cover OR gallery already exists.
            if place.image_url or place.gallery_images:
                skipped += 1
                self.stdout.write(
                    f"[{processed}/{total}] Skipping {place.name}: "
                    "photo already exists."
                )
                continue

            self.stdout.write(
                f"[{processed}/{total}] "
                f"{place.name} ({place.destination.name})"
            )

            try:
                photos, category = fetch_place_photos(place)

                if category:
                    self.stdout.write(f"  Commons category: {category}")
                else:
                    self.stdout.write("  Using place-name search.")

                if not photos:
                    self.stdout.write("  No relevant photos found.")
                    continue

                place.gallery_images = photos[:MAX_PHOTOS]
                update_fields = ["gallery_images"]

                # Set a cover only when no cover already exists.
                if not place.image_url:
                    place.image_url = place.gallery_images[0]["url"]
                    update_fields.append("image_url")

                place.save(update_fields=update_fields)

                saved_places += 1
                saved_photos += len(place.gallery_images)

                self.stdout.write(
                    self.style.SUCCESS(
                        f"  Saved {len(place.gallery_images)} photos."
                    )
                )

            except requests.RequestException as error:
                failed += 1
                self.stderr.write(
                    self.style.WARNING(f"  Wikimedia request failed: {error}")
                )
            except (ValueError, KeyError, TypeError) as error:
                failed += 1
                self.stderr.write(
                    self.style.WARNING(f"  Could not process place: {error}")
                )

            time.sleep(PAUSE_SECONDS)

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Photo fetching finished."))
        self.stdout.write(f"Places checked: {processed}")
        self.stdout.write(f"Places updated: {saved_places}")
        self.stdout.write(f"New photos saved: {saved_photos}")
        self.stdout.write(f"Skipped (existing photo): {skipped}")
        self.stdout.write(f"Failed: {failed}")
