from django.test import TestCase

from .models import Destination, Place


class AccessibilityAPIFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.destination = Destination.objects.create(
            slug="jaipur",
            name="Jaipur",
            lat=26.9,
            lng=75.8,
            south=26.7,
            west=75.6,
            north=27.1,
            east=76.0,
        )
        cls.other_destination = Destination.objects.create(
            slug="goa",
            name="Goa",
            lat=15.5,
            lng=73.8,
            south=15.0,
            west=73.5,
            north=16.0,
            east=74.0,
        )

        fixtures = [
            ("Full match", {"wheelchair": " YES "}),
            ("Wheelchair no", {"wheelchair": "no"}),
            ("Wheelchair limited", {"wheelchair": "limited"}),
            ("Unrecognized tags", {"wheelchair": "kerb"}),
            ("Missing tags", {}),
            ("Other yes", {"wheelchair": "yes"}),
            ("Another yes", {"wheelchair": "yes"}),
            ("Another no", {"wheelchair": "no"}),
        ]
        for osm_id, (name, tags) in enumerate(fixtures, start=1):
            Place.objects.create(
                destination=cls.destination,
                osm_type="node",
                osm_id=osm_id,
                name=name,
                category="attraction",
                lat=26.9,
                lng=75.8,
                tags=tags,
            )

        Place.objects.create(
            destination=cls.other_destination,
            osm_type="node",
            osm_id=100,
            name="Goa yes",
            category="attraction",
            lat=15.5,
            lng=73.8,
            tags={"wheelchair": "yes"},
        )

    def _names(self, **filters):
        response = self.client.get(
            "/api/accessibility",
            {"destination": self.destination.slug, "page_size": 100, **filters},
        )
        self.assertEqual(response.status_code, 200, response.content)
        return {place["name"] for place in response.json()["results"]}

    def test_wheelchair_filter_supports_all_statuses(self):
        self.assertEqual(
            self._names(wheelchair="yes"),
            {"Full match", "Other yes", "Another yes"},
        )
        self.assertEqual(
            self._names(wheelchair="no"),
            {"Wheelchair no", "Another no"},
        )
        self.assertEqual(
            self._names(wheelchair="limited"),
            {"Wheelchair limited"},
        )
        self.assertEqual(
            self._names(wheelchair="unknown"),
            {"Unrecognized tags", "Missing tags"},
        )

    def test_filter_respects_destination_and_serializes_only_accessibility_fields(self):
        self.assertEqual(
            self._names(wheelchair="yes", toilets_wheelchair="no", ramp="yes"),
            {"Full match", "Other yes", "Another yes"},
        )
        self.assertNotIn("Goa yes", self._names(wheelchair="yes"))
        response = self.client.get(
            "/api/accessibility",
            {"destination": self.destination.slug, "page_size": 100},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.json()["results"][0]),
            {"id", "name", "category", "source_url", "wheelchair_status"},
        )

    def test_unknown_values_are_not_no_and_results_are_paginated(self):
        response = self.client.get(
            "/api/accessibility",
            {
                "destination": self.destination.slug,
                "wheelchair": "unknown",
                "page": 1,
                "page_size": 1,
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["pagination"]["total"], 2)
        self.assertTrue(payload["pagination"]["has_next"])
        self.assertEqual(payload["results"][0]["wheelchair_status"], "unknown")

        second_page = self.client.get(
            "/api/accessibility",
            {
                "destination": self.destination.slug,
                "wheelchair": "unknown",
                "page": 2,
                "page_size": 1,
            },
        ).json()
        self.assertEqual(second_page["results"][0]["wheelchair_status"], "unknown")

    def test_invalid_filter_is_rejected_and_endpoint_is_read_only(self):
        response = self.client.get(
            "/api/accessibility",
            {"destination": self.destination.slug, "wheelchair": "unexpected"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.post("/api/accessibility").status_code, 405)
