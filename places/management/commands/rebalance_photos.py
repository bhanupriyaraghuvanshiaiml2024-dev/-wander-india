import re
import time

from django.core.management.base import BaseCommand, CommandError
from places.models import Place
from .fetch_photos import api_get, make_photo, COMMONS_API, PAUSE_SECONDS

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "WanderIndiaPhotoTool/1.0"}

CATEGORY_QUERIES = {
    'ghat': ['river ghat riverfront', 'riverfront boats steps', 'riverside architecture'],
    'restaurant': ['Goa restaurant food', 'Goan seafood restaurant', 'Goan cuisine traditional food', 'Goa vegetarian restaurant', 'Indian restaurant interior dining', 'Indian restaurant food photography', 'Indian curry rice thali', 'Indian traditional cuisine dishes', 'Indian vegetarian restaurant food thali', 'Indian restaurant dining food', 'Indian thali cuisine', 'Indian buffet restaurant food', 'Indian street side restaurant food', 'Indian food platter', 'Indian meal plate cuisine', 'Goan fish curry traditional food', 'Indian curry dishes photography', 'Indian dining table food'],
    'cafe': ['Goa cafe interior', 'Goa beach shack cafe', 'Goa coffee shop', 'cafe coffee interior', 'coffee shop cafe', 'cafe desserts', 'Indian bakery cafe'],
    'street_food': ['Goan street food', 'Goa local food market', 'Goan snacks traditional food', 'Indian street food chaat', 'Indian snacks street food', 'Indian street food dishes'],
    'temple': ['Hindu temple architecture', 'historic temple architecture', 'Indian temple'],
    'heritage': ['heritage architecture historic buildings', 'traditional local houses', 'historic Indian buildings'],
    'fort': ['fort palace architecture', 'Indian heritage fort architecture'],
    'viewpoint': ['mountain panoramic view', 'hill viewpoint', 'India scenic viewpoint', 'valley aerial view'],
    'waterfall': ['waterfall', 'India waterfall', 'water cascade nature'],
    'nature': ['mountain nature landscape', 'India park garden', 'scenic natural landscape'],
    'market': ['market bazaar shopping street', 'traditional street market', 'Indian bazaar', 'India shopping street'],
    'attraction': ['tourism landmarks', 'tourist attractions architecture', 'city landmarks'],
    'beach': ['beach coastline', 'tropical beach sea shore', 'Goa beach seaside', 'Goa coastline aerial', 'Palolem beach Goa', 'Baga beach Goa', 'Agonda beach Goa'],
    'church': ['Goa church Portuguese architecture', 'Old Goa Basilica Bom Jesus', 'Goa white church'],
    'heritage': ['Goa Portuguese heritage houses', 'Goa Latin Quarter Fontainhas', 'Goa colonial architecture'],
    'fort': ['Goa Aguada Fort', 'Goa Chapora Fort', 'Goa historic fort'],
    'market': ['Goa Anjuna flea market', 'Goa Mapusa market', 'Goa local bazaar'],
    'nature': ['Goa spice plantation', 'Goa tropical forest', 'Goa wildlife sanctuary'],
    'waterfall': ['Dudhsagar waterfall Goa', 'Goa waterfall nature'],
    'viewpoint': ['Goa scenic viewpoint', 'Goa coastline viewpoint', 'Goa sunset view'],
}

UNWANTED = re.compile(
    r"(logo|map|diagram|chart|flag|screenshot|poster|advertisement|stamp|coin)",
    re.IGNORECASE,
)


def fetch_query(query, max_pages=5):
    photos = []
    seen = set()
    continuation = {}

    for _ in range(max_pages):
        params = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": query,
            "gsrnamespace": 6,
            "gsrlimit": 50,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|mime",
            "iiurlwidth": 1200,
        }
        params.update(continuation)

        try:
            data = api_get(COMMONS_API, params)
        except Exception as exc:
            print(f"Search failed for '{query}': {exc}")
            break

        for page in data.get("query", {}).get("pages", {}).values():
            info_list = page.get("imageinfo", [])
            if not info_list:
                continue

            info = info_list[0]
            if info.get("mime") not in {"image/jpeg", "image/png", "image/webp"}:
                continue

            photo = make_photo(page, info)
            if photo["url"] and photo["url"] not in seen:
                photos.append(photo)
                seen.add(photo["url"])

        continuation = data.get("continue", {})
        if not continuation:
            break

        time.sleep(PAUSE_SECONDS)

    return photos


class Command(BaseCommand):
    help = "Collect and assign unique Wikimedia cover photos."

    def add_arguments(self, parser):
        parser.add_argument("--destination", required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        places = list(
            Place.objects.filter(destination__slug=options["destination"])
            .select_related("destination")
            .order_by("id")
        )

        if not places:
            raise CommandError("Destination not found.")

        kept_urls = set()
        needs_photo = {}

        for place in places:
            url = (place.image_url or "").strip()
            if url and url not in kept_urls:
                kept_urls.add(url)
            else:
                needs_photo.setdefault(place.category, []).append(place)

        self.stdout.write(
            f"Places: {len(places)} | Existing unique covers: {len(kept_urls)}"
        )
        self.stdout.write(
            f"Places needing new covers: {sum(map(len, needs_photo.values()))}"
        )

        if not needs_photo:
            self.stdout.write("All covers are already unique.")
            return

        city = places[0].destination.name.split("(")[0].strip()
        pools = {}

        for category, targets in needs_photo.items():
            queries = CATEGORY_QUERIES.get(
                category, [f"{city} tourism photography"]
            )
            pool = []
            seen = set()

            self.stdout.write(
                f"\nCollecting {category} photos (needed: {len(targets)})"
            )

            for query in queries:
                full_query = (
                    f"{city} {query}"
                    if category not in {"restaurant", "cafe", "street_food"}
                    else query
                )
                results = fetch_query(full_query)

                for photo in results:
                    if photo["url"] not in seen:
                        seen.add(photo["url"])
                        pool.append(photo)

                self.stdout.write(
                    f"  {query}: {len(results)} results; "
                    f"{len(pool)} unique candidates"
                )

            pools[category] = pool

        assignments = []
        assigned_urls = set(kept_urls)

        for category, targets in needs_photo.items():
            available = [
                photo for photo in pools[category]
                if photo["url"] not in assigned_urls
            ]

            for place, photo in zip(targets, available):
                assignments.append((place, photo))
                assigned_urls.add(photo["url"])

            assigned = min(len(targets), len(available))
            self.stdout.write(
                f"{category}: need {len(targets)}, "
                f"candidates {len(pools[category])}, "
                f"assignable {assigned}, short {len(targets) - assigned}"
            )

        self.stdout.write(
            f"\nTOTAL assignable: {len(assignments)} / "
            f"{sum(map(len, needs_photo.values()))}"
        )

        if not options["apply"]:
            self.stdout.write(
                self.style.WARNING(
                    "DRY RUN — database unchanged. "
                    "Use --apply only after checking the counts."
                )
            )
            return

        for place, photo in assignments:
            gallery = (
                place.gallery_images
                if isinstance(place.gallery_images, list)
                else []
            )

            if not any(
                isinstance(item, dict) and item.get("url") == photo["url"]
                for item in gallery
            ):
                gallery.append(photo)

            place.image_url = photo["url"]
            place.gallery_images = gallery
            place.save(update_fields=["image_url", "gallery_images"])

        self.stdout.write(
            self.style.SUCCESS(
                f"Saved {len(assignments)} unique covers. "
                "Existing gallery entries preserved."
            )
        )
