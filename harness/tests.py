import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.checks import run_checks
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.urls import resolve

from places import budget, geo, recommender, scoring
from places.models import Destination, Place


class PureHarnessTests(SimpleTestCase):
    def test_django_configuration_and_expected_routes_load(self):
        self.assertEqual(run_checks(), [])
        self.assertEqual(resolve("/").url_name, None)
        self.assertEqual(resolve("/api/destinations").func.__name__, "api_destinations")
        self.assertEqual(resolve("/api/places").func.__name__, "api_places")
        self.assertEqual(resolve("/api/accessibility").func.__name__, "api_accessibility")
        self.assertEqual(resolve("/api/geocode").func.__name__, "api_geocode")
        self.assertEqual(resolve("/api/recommend").func.__name__, "api_recommend")
        self.assertEqual(resolve("/api/itinerary").func.__name__, "api_itinerary")
        self.assertEqual(resolve("/api/budget").func.__name__, "api_budget")

    def test_hidden_gem_scoring_and_food_exclusion(self):
        hidden_place = SimpleNamespace(
            category="fort",
            tags={"historic": "fort"},
            sitelinks=0,
            is_hidden_gem=False,
            gem_score=0,
            gem_reason="",
        )
        scoring.score_place(hidden_place)
        self.assertTrue(hidden_place.is_hidden_gem)
        self.assertGreater(hidden_place.gem_score, 0)

        restaurant = SimpleNamespace(
            category="restaurant",
            tags={},
            sitelinks=0,
            is_hidden_gem=True,
            gem_score=5,
            gem_reason="",
        )
        scoring.score_place(restaurant)
        self.assertFalse(restaurant.is_hidden_gem)
        self.assertEqual(restaurant.gem_score, 0)

    def test_recommendations_match_interests_and_rank_hidden_gems(self):
        hidden = SimpleNamespace(
            category="fort",
            gem_score=2.5,
            is_hidden_gem=True,
            description="Historic fort",
            image_url="https://example.test/fort.jpg",
        )
        popular = SimpleNamespace(
            category="fort",
            gem_score=0.1,
            is_hidden_gem=False,
            description="",
            image_url="",
        )
        unrelated = SimpleNamespace(
            category="beach",
            gem_score=0.1,
            is_hidden_gem=False,
            description="",
            image_url="",
        )
        sights, foods = recommender.recommend(
            [popular, unrelated, hidden], ["history"], hidden_pref=0.9
        )
        self.assertEqual([item[0] for item in sights], [hidden, popular])
        self.assertEqual(foods, [])

    def test_budget_calculation_and_geolocation_helpers(self):
        estimate = budget.estimate(2, 1, level="mid", dest="goa")
        self.assertEqual(estimate["total"]["estimate"], 8000)
        self.assertEqual(estimate["currency"], "INR")
        self.assertFalse(estimate["verified"])

        automatic = budget.estimate(
            2, 1, level="auto", total_budget=9000, dest="goa"
        )
        self.assertEqual(automatic["level"], "mid")
        self.assertEqual(geo.haversine(0, 0, 0, 0), 0)
        groups = geo.kmeans([(0, 0), (0, 1)], 2)
        self.assertEqual(sorted(len(group) for group in groups), [1, 1])


class APISmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.destination = Destination.objects.create(
            slug="harness-goa",
            name="Harness Goa",
            lat=15.35,
            lng=74.0,
            south=14.9,
            west=73.67,
            north=15.8,
            east=74.34,
            style="leisure",
            tagline="Harness test fixture",
        )
        cls.hidden_fort = Place.objects.create(
            destination=cls.destination,
            osm_type="node",
            osm_id=901001,
            name="Fixture Hidden Fort",
            category="fort",
            lat=15.36,
            lng=74.01,
            description="A fixture fort",
            image_url="https://example.test/fort.jpg",
            gallery_images=[
                {
                    "url": "https://example.test/fort-gallery.jpg",
                    "title": "Fort gallery fixture",
                }
            ],
            tags={"historic": "fort", "wheelchair": "yes", "addr:city": "Goa"},
            gem_score=2.5,
            is_hidden_gem=True,
            gem_reason="Harness fixture",
        )
        cls.popular_beach = Place.objects.create(
            destination=cls.destination,
            osm_type="node",
            osm_id=901002,
            name="Fixture Popular Beach",
            category="beach",
            lat=15.37,
            lng=74.02,
            tags={"wheelchair": "limited"},
        )
        cls.restaurant = Place.objects.create(
            destination=cls.destination,
            osm_type="node",
            osm_id=901003,
            name="Fixture Restaurant",
            category="restaurant",
            lat=15.35,
            lng=74.0,
            tags={"wheelchair": "unknown"},
        )
        cls.cafe = Place.objects.create(
            destination=cls.destination,
            osm_type="node",
            osm_id=901004,
            name="Fixture Cafe",
            category="cafe",
            lat=15.34,
            lng=73.99,
            tags={"amenity": "cafe"},
        )

    def test_test_database_connection_and_fixture_model_validation(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            self.assertEqual(cursor.fetchone()[0], 1)

        for record in [self.destination, self.hidden_fort, self.popular_beach,
                       self.restaurant, self.cafe]:
            record.full_clean()

    def test_homepage_destinations_and_place_retrieval(self):
        homepage = self.client.get("/")
        self.assertEqual(homepage.status_code, 200)
        self.assertIn("Wander", homepage.content.decode("utf-8"))

        destinations = self.client.get("/api/destinations").json()["destinations"]
        destination = next(
            item for item in destinations if item["slug"] == "harness-goa"
        )
        self.assertEqual(destination["count"], 4)
        self.assertEqual(destination["name"], "Harness Goa")

        response = self.client.get(
            "/api/places",
            {
                "destination": "harness-goa",
                "lat": "15.35",
                "lng": "74.0",
            },
        )
        self.assertEqual(response.status_code, 200)
        places = response.json()["places"]
        self.assertEqual(len(places), 2)
        fort = next(item for item in places if item["name"] == "Fixture Hidden Fort")
        self.assertEqual(fort["gallery"][0]["url"],
                         "https://example.test/fort-gallery.jpg")
        self.assertEqual(fort["address"], "Goa")
        self.assertIn("distance_km", fort)

        hidden = self.client.get(
            "/api/places",
            {"destination": "harness-goa", "gem": "hidden"},
        ).json()["places"]
        self.assertEqual([item["name"] for item in hidden], ["Fixture Hidden Fort"])
        category = self.client.get(
            "/api/places",
            {"destination": "harness-goa", "category": "restaurant,cafe"},
        ).json()["places"]
        self.assertEqual({item["category"] for item in category},
                         {"restaurant", "cafe"})

    def test_accessibility_filters_and_pagination(self):
        response = self.client.get(
            "/api/accessibility",
            {"destination": "harness-goa", "wheelchair": "yes"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["name"] for item in response.json()["results"]],
            ["Fixture Hidden Fort"],
        )
        self.assertEqual(
            response.json()["results"][0]["wheelchair_status"], "yes"
        )

        unknown = self.client.get(
            "/api/accessibility",
            {
                "destination": "harness-goa",
                "wheelchair": "unknown",
                "page_size": "1",
            },
        )
        self.assertEqual(unknown.status_code, 200)
        self.assertTrue(unknown.json()["pagination"]["has_next"])
        self.assertEqual(
            unknown.json()["results"][0]["wheelchair_status"], "unknown"
        )

        invalid = self.client.get(
            "/api/accessibility",
            {"destination": "harness-goa", "page": "not-a-number"},
        )
        self.assertEqual(invalid.status_code, 400)

    @patch("places.views.requests.get")
    def test_geolocation_endpoint_uses_external_api_response_safely(self, mock_get):
        response = Mock()
        response.json.return_value = [
            {
                "display_name": "Fixture location",
                "lat": "15.4",
                "lon": "74.1",
            }
        ]
        response.raise_for_status.return_value = None
        mock_get.return_value = response

        result = self.client.get("/api/geocode", {"q": "fixture"} )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["results"][0]["lat"], 15.4)
        mock_get.assert_called_once()

        mock_get.side_effect = __import__("requests").Timeout
        unavailable = self.client.get("/api/geocode", {"q": "fixture"})
        self.assertEqual(unavailable.status_code, 502)

    def test_recommendation_endpoint_returns_expected_groups(self):
        response = self.client.post(
            "/api/recommend",
            data=json.dumps(
                {
                    "destination": "harness-goa",
                    "interests": ["history", "food"],
                    "hidden_pref": 0.9,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("sights", payload)
        self.assertIn("food", payload)
        self.assertEqual(payload["sights"][0]["name"], "Fixture Hidden Fort")
        self.assertEqual(payload["food"][0]["name"], "Fixture Restaurant")
        self.assertGreater(payload["sights"][0]["score"], 0)

    def test_itinerary_endpoint_generates_days_and_suggested_food(self):
        response = self.client.post(
            "/api/itinerary",
            data=json.dumps(
                {
                    "destination": "harness-goa",
                    "place_ids": [self.hidden_fort.id],
                    "days": 1,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        days = response.json()["days"]
        self.assertEqual(len(days), 1)
        self.assertTrue(any(
            place["suggested"] for place in days[0]["places"]
        ))
        self.assertTrue(all(
            "lat" in place and "name" in place
            for place in days[0]["places"]
        ))
        self.assertGreaterEqual(days[0]["km"], 0)

    def test_budget_endpoint_returns_estimate_and_rejects_bad_numbers(self):
        response = self.client.post(
            "/api/budget",
            data=json.dumps(
                {
                    "destination": "harness-goa",
                    "days": 2,
                    "travelers": 1,
                    "level": "mid",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"]["estimate"], 8000)
        self.assertFalse(response.json()["verified"])

        invalid = self.client.post(
            "/api/budget",
            data=json.dumps({"days": "invalid"}),
            content_type="application/json",
        )
        self.assertEqual(invalid.status_code, 400)


__all__ = ["PureHarnessTests", "APISmokeTests"]
