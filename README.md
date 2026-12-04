# Wander India – Smart Travel Discovery (Django + PostgreSQL)

Destinations: Varanasi, Jaipur, Amritsar (traditional) and Goa, Manali (leisure).

## Setup
1. Create the database:  `createdb travel_db`  (or use pgAdmin). Set `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_NAME` env vars if yours differ from the defaults in `config/settings.py`.
2. `python -m venv venv` and activate it, then `pip install -r requirements.txt`
3. `python manage.py makemigrations places && python manage.py migrate`
4. `python manage.py ingest all`   (fetches real data for all 5 destinations; 10-20 minutes) or one at a time: `python manage.py ingest varanasi`
5. `python manage.py runserver` and open http://127.0.0.1:8000

## How data flows
Overpass API (OpenStreetMap) -> places, coordinates, tags | Wikidata + Wikipedia + Wikimedia Commons -> descriptions, photos, popularity proxy | Nominatim -> typed-location search.
Everything is stored in PostgreSQL by `ingest`; the app never calls these APIs per click, except Nominatim for "starting from" search.

## Hidden-gem rule (places/scoring.py)
interest (by category + tag richness) divided by popularity (Wikipedia language editions, +3 if a Wikidata entry exists). Popularity below 6 = hidden gem. Food: independent (no chain brand, no Wikidata).

## Honest limits
No ratings or reviews exist in open data, so none are shown. Budget numbers are rule-based estimates (places/budget.py). OSM coverage of small eateries is uneven.

## Add a destination
The five current ones live in `DESTINATIONS`. To add another, add an entry (with `style` = traditional or leisure) in `places/management/commands/ingest.py`, then `python manage.py ingest <slug>`.
