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



def relevant_title(title, place_name, destination=""):
    def words(value):
        return set(re.findall(r"[a-z0-9]+", value.lower()))

    ignored = {"the", "of", "and", "at", "in", "shri", "sri"}
    name_words = words(place_name) - ignored
    title_words = words(title)

    if not name_words or not name_words.issubset(title_words):
        return False

    ambiguous = {
        "ram", "raja", "naya", "gola", "ganesh",
        "janki", "jain", "balaji", "lanka"
    }

    if name_words & ambiguous:
        destination_words = words(destination)
        city_terms = {"varanasi", "banaras", "benares", "kashi"}
        return bool(title_words & (destination_words | city_terms))

    return True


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
    seen_urls = set()

    for page in pages.values():
        title = page.get("title", "")

        if unwanted_title(title):
            continue

        if strict_match and not relevant_title(
            title, place.name, place.destination.name
        ):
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

        if photo["url"] and photo["url"] not in seen_urls:
            photos.append(photo)
            seen_urls.add(photo["url"])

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
    return extract_photos(pages, place, strict_match=True)


def search_commons_photos(place):
    name = place.name.strip()
    destination = place.destination.name

    known_aliases = {
        "dashashvamedh ghat": [
            "Dashashwamedh Ghat", "Dasaswamedh Ghat"
        ],
        "naya ghat": ["Naya Ghat Varanasi", "Naya Ghat Banaras"],
    }
    aliases = known_aliases.get(name.lower(), [])
    search_names = [name] + aliases

    queries = []
    for alias in search_names:
        queries.extend([
            f'intitle:"{alias}"',
            f'"{alias}" {destination}',
            f'"{alias}" Varanasi Ganga',
        ])

    for query in dict.fromkeys(queries):
        data = api_get(
            COMMONS_API,
            {
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrsearch": query,
                "gsrnamespace": 6,
                "gsrlimit": 50,
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|mime",
                "iiurlwidth": 900,
            },
        )
        pages = data.get("query", {}).get("pages", {})
        photos = extract_photos(pages, place, strict_match=False)

        if photos:
            return photos

    return []


def discover_commons_category(place):
    data = api_get(
        COMMONS_API,
        {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": f'intitle:"{place.name}"',
            "gsrnamespace": 14,
            "gsrlimit": 10,
        },
    )

    pages = data.get("query", {}).get("pages", {})

    for page in pages.values():
        title = page.get("title", "")
        category = title.removeprefix("Category:").strip()

        if category and relevant_title(title, place.name):
            return category

    return None


def fetch_place_photos(place):
    category = None
    photos = []

    if place.wikidata:
        category = get_commons_category(place.wikidata)

    if not category:
        category = discover_commons_category(place)

    if category:
        photos = fetch_commons_photos(category, place)

    if not photos:
        photos = search_commons_photos(place)

    return photos, category


def fetch_category_fallback(place):
    # Generic photos are allowed only for food and cafe categories.
    if place.category not in {"cafe", "restaurant", "street_food"}:
        return []

    destination = place.destination.name
    name = place.name.lower()

    if place.category == "cafe":
        subject = "cafe coffee desserts cosy interior"
    elif place.category == "restaurant":
        if any(word in name for word in ("bhojanalay", "dhaba", "thali", "traditional")):
            subject = "traditional Indian restaurant thali dining"
        else:
            subject = "Indian restaurant food dining"
    elif place.category == "street_food":
        subject = "Indian street food chaat kachori jalebi snacks"
    elif place.category == "ghat":
        subject = "Varanasi Ganga ghat river boats"
    elif place.category == "temple":
        subject = "Indian temple architecture"
    elif place.category == "heritage":
        subject = "Indian heritage historic architecture"
    elif place.category == "market":
        subject = "Indian traditional market colourful shops"
    elif place.category == "attraction":
        subject = "Varanasi tourist attraction scenery"
    else:
        subject = f"{destination} travel photography"

    query = f"{destination} {subject}"

    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": query,
        "gsrnamespace": 6,
        "gsrlimit": 50,
        "prop": "imageinfo",
        "iiprop": "url|extmetadata|mime",
        "iiurlwidth": 900,
    }
    data = api_get(COMMONS_API, params)
    pages = data.get("query", {}).get("pages", {})
    photos = extract_photos(pages, place, strict_match=False)

    if place.category == "ghat":
        photos = [
            photo for photo in photos
            if any(term in photo["title"].lower()
                   for term in ("ghat", "ganga", "varanasi", "banaras"))
            and "barge" not in photo["title"].lower()
        ]

    return photos


class Command(BaseCommand):
    help = "Fetch relevant real photos from Wikimedia Commons."

    def add_arguments(self, parser):
        parser.add_argument("--place-id", type=int)
        parser.add_argument("--destination", type=str)
        parser.add_argument("--all", action="store_true")
        parser.add_argument("--limit", type=int)
        parser.add_argument("--offset", type=int, default=0)
        parser.add_argument("--fix-duplicates", action="store_true")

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
        if options["fix_duplicates"] and not options["destination"]:
            raise CommandError("Use --fix-duplicates with --destination SLUG.")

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

        total = places.count()

        if total == 0:
            raise CommandError("No matching places found.")

        used_urls = set()
        if not options["fix_duplicates"]:
            if options["destination"]:
                existing_places = Place.objects.filter(
                    destination__slug=options["destination"]
                )
            elif options["all"]:
                existing_places = Place.objects.all()
            else:
                selected_place = places.first()
                existing_places = (
                    Place.objects.filter(destination=selected_place.destination)
                    if selected_place else Place.objects.none()
                )

            used_urls.update(
                existing_places.exclude(image_url="")
                .values_list("image_url", flat=True)
            )

        if options["fix_duplicates"]:
            all_places = Place.objects.filter(
                destination__slug=options["destination"]
            ).exclude(image_url="").order_by("id")
            seen = set()
            duplicate_ids = set()
            for item in all_places:
                if item.image_url in seen:
                    duplicate_ids.add(item.id)
                seen.add(item.image_url)
                used_urls.add(item.image_url)

            places = places.filter(id__in=duplicate_ids)

        start = options["offset"]
        if options["limit"] is not None:
            places = places[start:start + options["limit"]]
        elif start:
            places = places[start:]

        total = places.count()
        if total == 0:
            if options["fix_duplicates"]:
                self.stdout.write("No duplicate cover URLs found.")
                return
            raise CommandError("No matching places found.")

        self.stdout.write(f"Starting photo fetch for {total} places.")

        processed = 0
        saved_places = 0
        saved_photos = 0
        skipped = 0
        failed = 0
        fallback_cache = {}
        fallback_index = {}

        for place in places:
            processed += 1

            if options["fix_duplicates"]:
                self.stdout.write(f"[{processed}/{total}] Checking {place.name}")
                try:
                    landmark_categories = {
                        "ghat", "temple", "heritage", "market", "attraction"
                    }

                    if place.category in landmark_categories:
                        candidates, commons_category = fetch_place_photos(place)
                    else:
                        key = place.category
                        if key not in fallback_cache:
                            fallback_cache[key] = fetch_category_fallback(place)
                            fallback_index[key] = 0
                        candidates = fallback_cache[key][fallback_index[key]:]

                    replacement = next(
                        (photo for photo in candidates if photo["url"] not in used_urls),
                        None,
                    )
                    if replacement:
                        if place.category not in landmark_categories:
                            fallback_index[key] += candidates.index(replacement) + 1
                        place.image_url = replacement["url"]
                        place.save(update_fields=["image_url"])
                        used_urls.add(replacement["url"])
                        saved_places += 1
                        saved_photos += 1
                        self.stdout.write(self.style.SUCCESS(
                            f"  Replaced with: {replacement['title']}"
                        ))
                    else:
                        skipped += 1
                        self.stdout.write(
                            "  No unique replacement found; keeping existing cover."
                        )
                except requests.RequestException as error:
                    failed += 1
                    self.stderr.write(self.style.WARNING(str(error)))
                except (ValueError, KeyError, TypeError) as error:
                    failed += 1
                    self.stderr.write(self.style.WARNING(str(error)))
                time.sleep(PAUSE_SECONDS)
                continue

            # Keep existing covers; use the first gallery photo if cover is missing.
            if place.image_url:
                skipped += 1
                self.stdout.write(
                    f"[{processed}/{total}] Skipping {place.name}: cover already exists."
                )
                continue

            if place.gallery_images:
                first_photo = place.gallery_images[0]
                if (
                    isinstance(first_photo, dict)
                    and first_photo.get("url")
                    and first_photo["url"] not in used_urls
                ):
                    place.image_url = first_photo["url"]
                    used_urls.add(first_photo["url"])
                    place.save(update_fields=["image_url"])
                    saved_places += 1
                    self.stdout.write(self.style.SUCCESS(
                        f"[{processed}/{total}] Set cover from existing gallery: {place.name}"
                    ))
                    continue

                self.stdout.write(
                    f"[{processed}/{total}] Existing gallery photo is duplicate/invalid; searching for a replacement."
                )

            self.stdout.write(
                f"[{processed}/{total}] "
                f"{place.name} ({place.destination.name})"
            )

            try:
                photos, category = fetch_place_photos(place)
                photos = [
                    photo for photo in photos
                    if photo["url"] not in used_urls
                ]

                if category:
                    self.stdout.write(f"  Commons category: {category}")
                else:
                    self.stdout.write("  Using place-name search.")

                if not photos:
                    key = place.category
                    if key not in fallback_cache:
                        fallback_cache[key] = fetch_category_fallback(place)
                        fallback_index[key] = 0

                    pool = fallback_cache[key]
                    if not pool:
                        self.stdout.write("  No category fallback photos found.")
                        continue

                    available = [
                        photo for photo in pool
                        if photo["url"] not in used_urls
                    ]
                    if not available:
                        self.stdout.write("  No unused category photos left.")
                        continue

                    photos = [available[0]]
                    fallback_index[key] += 1
                    self.stdout.write("  Using category-specific Varanasi fallback.")


                place.gallery_images = photos[:MAX_PHOTOS]
                update_fields = ["gallery_images"]

                # Set a cover only when no cover already exists.
                if not place.image_url:
                    place.image_url = place.gallery_images[0]["url"]
                    update_fields.append("image_url")

                place.save(update_fields=update_fields)
                if place.image_url:
                    used_urls.add(place.image_url)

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
