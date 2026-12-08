# Wander India Codebase Harness Report

- **Overall status:** WARNING
- **Generated:** 2026-12-08T12:08:19+05:30
- **Python:** 3.12.10
- **Django:** 5.2.20
- **Database engine:** django.db.backends.postgresql

## Test summary

- PASS: 17
- FAIL: 0
- WARNING / not run: 0
- Code/configuration warnings: 6

## Passed tests

- **PASS** Django system checks
- **PASS** Migration/model state check
- **PASS** harness.tests.PureHarnessTests.test_budget_calculation_and_geolocation_helpers
- **PASS** harness.tests.PureHarnessTests.test_django_configuration_and_expected_routes_load
- **PASS** harness.tests.PureHarnessTests.test_hidden_gem_scoring_and_food_exclusion
- **PASS** harness.tests.PureHarnessTests.test_recommendations_match_interests_and_rank_hidden_gems
- **PASS** harness.tests.APISmokeTests.test_accessibility_filters_and_pagination
- **PASS** harness.tests.APISmokeTests.test_budget_endpoint_returns_estimate_and_rejects_bad_numbers
- **PASS** harness.tests.APISmokeTests.test_geolocation_endpoint_uses_external_api_response_safely
- **PASS** harness.tests.APISmokeTests.test_homepage_destinations_and_place_retrieval
- **PASS** harness.tests.APISmokeTests.test_itinerary_endpoint_generates_days_and_suggested_food
- **PASS** harness.tests.APISmokeTests.test_recommendation_endpoint_returns_expected_groups
- **PASS** harness.tests.APISmokeTests.test_test_database_connection_and_fixture_model_validation
- **PASS** places.tests.AccessibilityAPIFilterTests.test_filter_respects_destination_and_serializes_only_accessibility_fields
- **PASS** places.tests.AccessibilityAPIFilterTests.test_invalid_filter_is_rejected_and_endpoint_is_read_only
- **PASS** places.tests.AccessibilityAPIFilterTests.test_unknown_values_are_not_no_and_results_are_paginated
- **PASS** places.tests.AccessibilityAPIFilterTests.test_wheelchair_filter_supports_all_statuses

## Failed tests

- None.

## Not run

- None.

## API endpoint map

- `/` → `places.views.index`
- `/api/accessibility` → `places.views.api_accessibility`
- `/api/budget` → `places.views.api_budget` (CSRF-exempt)
- `/api/destinations` → `places.views.api_destinations`
- `/api/geocode` → `places.views.api_geocode`
- `/api/itinerary` → `places.views.api_itinerary` (CSRF-exempt)
- `/api/places` → `places.views.api_places`
- `/api/recommend` → `places.views.api_recommend` (CSRF-exempt)

## Django models

- **places.Destination**
  - `id: BigAutoField`
  - `slug: SlugField`
  - `name: CharField`
  - `lat: FloatField`
  - `lng: FloatField`
  - `south: FloatField`
  - `west: FloatField`
  - `north: FloatField`
  - `east: FloatField`
  - `style: CharField`
  - `tagline: CharField`
- **places.Place**
  - `id: BigAutoField`
  - `destination: ForeignKey -> places.Destination`
  - `osm_type: CharField`
  - `osm_id: BigIntegerField`
  - `name: CharField`
  - `category: CharField`
  - `lat: FloatField`
  - `lng: FloatField`
  - `cuisine: CharField`
  - `opening_hours: CharField`
  - `website: URLField`
  - `description: TextField`
  - `image_url: URLField`
  - `gallery_images: JSONField`
  - `wikidata: CharField`
  - `sitelinks: IntegerField`
  - `tags: JSONField`
  - `gem_score: FloatField`
  - `is_hidden_gem: BooleanField`
  - `classification_locked: BooleanField`
  - `gem_reason: CharField`

## Dependencies and configuration

- `requirements.txt`: django, psycopg2-binary, requests
- Imported project modules: django, dotenv, html, json, math, os, pathlib, places, re, requests, sys, time, urllib
- Missing imported modules: none detected
- Installed but undeclared imports: dotenv (distribution: python-dotenv)
- Secret values and database credentials are never included in this report.

## External integrations and referenced hosts

- `commons.wikimedia.org` — `places/management/commands/fetch_photos.py`, `places/management/commands/ingest.py`, `places/management/commands/rebalance_photos.py`, `templates/index.html`
- `en.wikipedia.org` — `places/management/commands/ingest.py`
- `fonts.googleapis.com` — `templates/index.html`, `templates/indexx.html`
- `nominatim.openstreetmap.org` — `places/views.py`
- `overpass-api.de` — `places/management/commands/ingest.py`
- `overpass.kumi.systems` — `places/management/commands/ingest.py`
- `unpkg.com` — `templates/index.html`, `templates/indexx.html`
- `www.google.com` — `templates/index.html`, `templates/indexx.html`
- `www.openstreetmap.org` — `places/views.py`
- `www.wikidata.org` — `places/management/commands/fetch_photos.py`, `places/management/commands/ingest.py`

## Warnings

- **WARNING** Django is using the development SECRET_KEY fallback. Its value is intentionally not included in this report.
- **WARNING** DEBUG is enabled in the current settings; review this before production deployment.
- **WARNING** ALLOWED_HOSTS accepts every host in the current settings.
- **WARNING** Installed imports missing from requirements.txt: dotenv (distribution: python-dotenv)
- **WARNING** Repeated literal dictionary keys were found; Python keeps only the last value for each repeated key.
- **WARNING** These POST API routes are CSRF-exempt: /api/budget, /api/itinerary, /api/recommend. Confirm this is intentional for the application's client/auth model.

## Missing or unverified implementations

- Production database records are intentionally not queried or validated; only fixture records in Django's isolated test database are checked.
- Live Wikimedia/Nominatim/Overpass requests and management-command ingestion are not executed by the harness. Geocoding is tested with a mocked response.
- Accessibility serialization currently covers the wheelchair status field; other accessibility dimensions are not represented in the inspected API.

## Potential bugs

- **WARNING** Malformed JSON request bodies are silently converted to an empty object by places.views._json.
- **WARNING** The recommendation endpoint converts hidden_pref to float outside input-validation handling; malformed values can raise a server error.
- **WARNING** The itinerary endpoint converts days to int without a validation response; malformed values can raise a server error.
- **WARNING** Duplicate key: rebalance_photos.py:26 repeats dictionary key 'heritage' (first at line 17)
- **WARNING** Duplicate key: rebalance_photos.py:27 repeats dictionary key 'fort' (first at line 18)
- **WARNING** Duplicate key: rebalance_photos.py:31 repeats dictionary key 'viewpoint' (first at line 19)
- **WARNING** Duplicate key: rebalance_photos.py:30 repeats dictionary key 'waterfall' (first at line 20)
- **WARNING** Duplicate key: rebalance_photos.py:29 repeats dictionary key 'nature' (first at line 21)
- **WARNING** Duplicate key: rebalance_photos.py:28 repeats dictionary key 'market' (first at line 22)

## Recommendations

- Add `python-dotenv` to `requirements.txt`; the settings module imports `dotenv`, but the dependency is not declared.
- Validate numeric POST inputs and return client errors for malformed JSON instead of allowing server errors or silently defaulting.
- Review CSRF policy for the three POST API endpoints and configure production secret/debug/host settings.
- Add an explicit data-quality management command if production records need auditing; this harness deliberately avoids production database access.
