import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from places.models import Place


class Command(BaseCommand):
    help = "Import exported cover and gallery photos."

    def add_arguments(self, parser):
        parser.add_argument("--file", default="place_photos_export_updated.json")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        file_path = Path(options["file"])
        if not file_path.is_absolute():
            file_path = Path(settings.BASE_DIR) / file_path

        if not file_path.is_file():
            raise CommandError(f"File not found: {file_path}")

        try:
            with file_path.open(encoding="utf-8") as file:
                rows = json.load(file)
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError(f"Invalid export file: {exc}") from exc

        if not isinstance(rows, list):
            raise CommandError("Export must contain a JSON list.")

        allowed = {"jaipur", "amritsar", "varanasi"}
        prepared = []
        seen = set()

        for number, row in enumerate(rows, 1):
            if not isinstance(row, dict):
                raise CommandError(f"Invalid record: {number}")

            slug = row.get("destination__slug")
            osm_type = row.get("osm_type")
            osm_id = row.get("osm_id")
            cover = row.get("image_url")
            gallery = row.get("gallery_images", [])

            if slug not in allowed or not osm_type or osm_id is None:
                raise CommandError(f"Invalid place identity at record {number}")

            if not isinstance(cover, str) or not cover.strip():
                raise CommandError(f"Missing cover at record {number}")

            if not isinstance(gallery, list):
                raise CommandError(f"Invalid gallery at record {number}")

            key = (slug, osm_type, osm_id)
            if key in seen:
                raise CommandError(f"Duplicate place: {key}")

            seen.add(key)
            prepared.append((key, cover.strip(), gallery))

        matched = missing = cover_changes = gallery_changes = 0

        with transaction.atomic():
            for (slug, osm_type, osm_id), cover, incoming in prepared:
                place = Place.objects.select_for_update().filter(
                    destination__slug=slug,
                    osm_type=osm_type,
                    osm_id=osm_id,
                ).first()

                if place is None:
                    missing += 1
                    continue

                matched += 1
                existing = place.gallery_images
                if not isinstance(existing, list):
                    existing = []

                merged = []
                urls = set()

                for photo in existing + incoming:
                    if not isinstance(photo, dict):
                        continue

                    url = photo.get("url")
                    if not isinstance(url, str) or not url.strip():
                        continue
                    if url in urls:
                        continue

                    urls.add(url)
                    merged.append(photo)

                cover_changed = place.image_url != cover
                gallery_changed = place.gallery_images != merged

                cover_changes += int(cover_changed)
                gallery_changes += int(gallery_changed)

                if options["apply"] and (cover_changed or gallery_changed):
                    place.image_url = cover
                    place.gallery_images = merged
                    place.save(update_fields=["image_url", "gallery_images"])

            if not options["apply"]:
                transaction.set_rollback(True)

        self.stdout.write(f"Export records: {len(prepared)}")
        self.stdout.write(f"Matched places: {matched}")
        self.stdout.write(f"Places not found: {missing}")
        self.stdout.write(f"Cover changes: {cover_changes}")
        self.stdout.write(f"Gallery changes: {gallery_changes}")

        if options["apply"]:
            self.stdout.write(self.style.SUCCESS("Photo import completed."))
        else:
            self.stdout.write(self.style.WARNING(
                "DRY RUN: No database changes made. Use --apply to import."
            ))
