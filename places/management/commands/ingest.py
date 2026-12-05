"""python manage.py ingest goa  -> Overpass (OSM) + Wikidata/Wikipedia/Commons -> PostgreSQL -> gem scores."""
import time
from urllib.parse import quote

import requests
from django.core.management.base import BaseCommand, CommandError

from places.models import Destination, Place
from places.scoring import categorize, apply_scores

OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
UA = {"User-Agent": "SmartTravelDiscovery/1.0 (college project)"}

# To support a new destination, add an entry here and run `ingest <slug>`.
DESTINATIONS = {
    # Traditional / cultural
    "varanasi": dict(name="Varanasi (Banaras)", style="traditional", tagline="Ghats, temples and the oldest living city",
                     lat=25.3176, lng=83.0100, south=25.20, west=82.90, north=25.40, east=83.10),
    "jaipur": dict(name="Jaipur", style="traditional", tagline="Forts, palaces and bazaars of Rajasthan",
                   lat=26.9124, lng=75.7873, south=26.80, west=75.70, north=27.05, east=75.90),
    "amritsar": dict(name="Amritsar", style="traditional", tagline="The Golden Temple and Punjabi heritage",
                     lat=31.6340, lng=74.8723, south=31.55, west=74.80, north=31.70, east=74.95),
    # Leisure / modern
    "goa": dict(name="Goa", style="leisure", tagline="Beaches, forts and susegad",
                lat=15.35, lng=74.0, south=14.90, west=73.67, north=15.80, east=74.34),
    "manali": dict(name="Manali", style="leisure", tagline="Himalayan valleys, cafes and waterfalls",
                   lat=32.2432, lng=77.1892, south=32.10, west=77.05, north=32.40, east=77.25),
}

FILTERS = [
    'nwr["tourism"~"^(attraction|viewpoint)$"]', 'nwr["natural"="beach"]', 'nwr["waterway"="waterfall"]',
    'nwr["historic"~"^(fort|castle|ruins|monument|archaeological_site|palace|city_gate|temple)$"]', 'nwr["leisure"="nature_reserve"]',
    # temples, gurdwaras, churches, mosques: only ones with a Wikidata entry, a tourism tag or a historic tag (keeps noise down)
    'nwr["amenity"="place_of_worship"]["wikidata"]', 'nwr["amenity"="place_of_worship"]["tourism"]',
    'nwr["amenity"="place_of_worship"]["historic"]',
    # ghats (Varanasi) are mapped as piers
    'nwr["name"~"Ghat",i]',
    'nwr["amenity"~"^(restaurant|cafe|fast_food|marketplace)$"]',
]



def commons_url(filename):
    filename = filename.replace("File:", "").replace(" ", "_")
    return (
        "https://commons.wikimedia.org/wiki/Special:FilePath/"
        + quote(filename)
        + "?width=1200"
    )

class Command(BaseCommand):
    help = "Fetch real place data for a destination and store it in PostgreSQL."

    def add_arguments(self, parser):
        parser.add_argument("slug", nargs="?", default="goa")
        parser.add_argument("--skip-wikidata", action="store_true")

    def handle(self, *args, **o):
        slug = o["slug"]
        if slug == "all":
            for i, s in enumerate(DESTINATIONS):
                if i:
                    time.sleep(15)  # be polite to the public Overpass servers
                self.stdout.write(self.style.MIGRATE_HEADING(f"=== {s} ==="))
                self.ingest_one(s, o)
            return
        self.ingest_one(slug, o)

    def ingest_one(self, slug, o):
        if slug not in DESTINATIONS:
            raise CommandError(f"Unknown destination '{slug}'. Use one of: {', '.join(DESTINATIONS)} or 'all'.")
        cfg = DESTINATIONS[slug]
        dest, _ = Destination.objects.update_or_create(slug=slug, defaults=cfg)
        bbox = f"{cfg['south']},{cfg['west']},{cfg['north']},{cfg['east']}"
        query = "[out:json][timeout:180];(" + "".join(f'{f}["name"]({bbox});' for f in FILTERS) + ");out center tags;"
        self.stdout.write("Querying Overpass (can take a minute)...")
        elements = self.fetch(query)
        n = 0
        for el in elements:
            t = el.get("tags", {})
            cat = categorize(t)
            lat = el.get("lat") or el.get("center", {}).get("lat")
            lng = el.get("lon") or el.get("center", {}).get("lon")
            if not cat or lat is None:
                continue
            image = ""
            if str(t.get("wikimedia_commons", "")).startswith("File:"):
                image = commons_url(t["wikimedia_commons"])
            elif str(t.get("image", "")).startswith("http"):
                image = t["image"]
            Place.objects.update_or_create(osm_type=el["type"], osm_id=el["id"], defaults=dict(
                destination=dest, name=t["name"][:255], category=cat, lat=lat, lng=lng,
                cuisine=t.get("cuisine", "")[:200], opening_hours=t.get("opening_hours", "")[:255],
                website=t.get("website", "")[:500] if t.get("website", "").startswith("http") else "",
                description=t.get("description", ""), image_url=image[:700],
                wikidata=t.get("wikidata", "") if t.get("wikidata", "").startswith("Q") else "", tags=t))
            n += 1
        self.stdout.write(self.style.SUCCESS(f"Saved {n} places."))
        if not o["skip_wikidata"]:
            self.enrich(dest)
        self.stdout.write(f"Scored {apply_scores(dest)} places. Done.")

    def fetch(self, q):
        for attempt in range(3):
            for url in OVERPASS:
                try:
                    r = requests.post(url, data={"data": q}, headers=UA, timeout=200)
                    if r.status_code == 200:
                        return r.json()["elements"]
                except requests.RequestException:
                    pass
            time.sleep(10 * (attempt + 1))
        raise CommandError("Overpass API unreachable. Check your internet and retry.")

    def enrich(self, dest):
        qs = Place.objects.filter(destination=dest).exclude(wikidata="")
        ids = list(qs.values_list("wikidata", flat=True).distinct())
        self.stdout.write(f"Enriching {len(ids)} places from Wikidata/Wikipedia...")
        info = {}
        for i in range(0, len(ids), 40):
            try:
                r = requests.get("https://www.wikidata.org/w/api.php", headers=UA, timeout=60, params={
                    "action": "wbgetentities", "ids": "|".join(ids[i:i + 40]), "format": "json",
                    "props": "descriptions|sitelinks|claims", "languages": "en"}).json()
            except (requests.RequestException, ValueError):
                self.stdout.write("  Wikidata batch failed, skipping it.")
                continue
            for qid, e in r.get("entities", {}).items():
                sl = e.get("sitelinks", {})
                skip = ("commonswiki", "specieswiki", "metawiki", "wikidatawiki")
                img = ""
                try:
                    img = commons_url(e["claims"]["P18"][0]["mainsnak"]["datavalue"]["value"])
                except (KeyError, IndexError):
                    pass
                info[qid] = dict(n=len([k for k in sl if k.endswith("wiki") and k not in skip]), img=img,
                                 desc=e.get("descriptions", {}).get("en", {}).get("value", ""),
                                 title=sl.get("enwiki", {}).get("title"))
            time.sleep(1)
        for p in qs:
            d = info.get(p.wikidata)
            if not d:
                continue
            p.sitelinks = d["n"]
            if d["img"]:
             p.image_url = d["img"]
            if not p.description and d["title"]:
                try:
                    s = requests.get("https://en.wikipedia.org/api/rest_v1/page/summary/" + quote(d["title"]),
                                     headers=UA, timeout=15).json()
                    p.description = (s.get("extract") or "")[:500]
                except (requests.RequestException, ValueError):
                    pass
                time.sleep(0.2)
            p.description = p.description or d["desc"]
            p.save()
