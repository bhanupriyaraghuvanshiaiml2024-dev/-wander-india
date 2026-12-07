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
            tags={
                "wheelchair": "yes",
            },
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
        self.assertEqual(self._names(wheelchair="no"), {"Wheelchair no", "Another no"})
        self.assertEqual(self._names(wheelchair="limited"), {"Wheelchair limited"})
        self.assertEqual(self._names(wheelchair="unknown"), {"Unrecognized tags", "Missing tags"})

    def test_filter_respects_destination_and_ignores_removed_attributes(self):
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
        place = response.json()["results"][0]
        self.assertEqual(
            set(place),
            {"id", "name", "category", "source_url", "wheelchair_status"},
        )

    def test_unknown_values_are_not_treated_as_no_and_results_are_paginated(self):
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

    def test_invalid_filter_value_is_rejected_and_endpoint_is_read_only(self):
        response = self.client.get(
            "/api/accessibility",
            {"destination": self.destination.slug, "wheelchair": "unexpected"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.client.post("/api/accessibility").status_code,
            405,
        )


class PlaceSerializationOpeningHoursTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        destination = Destination.objects.create(
            slug="jaipur",
            name="Jaipur",
            lat=26.9,
            lng=75.8,
            south=26.7,
            west=75.6,
            north=27.1,
            east=76.0,
        )
        cls.tagged_place = Place.objects.create(
            destination=destination,
            osm_type="node",
            osm_id=201,
            name="Opening hours source",
            category="attraction",
            lat=26.9,
            lng=75.8,
            opening_hours="Different model value",
            tags={"opening_hours": "Mo-Su 09:00-17:00"},
        )
        cls.untagged_place = Place.objects.create(
            destination=destination,
            osm_type="node",
            osm_id=202,
            name="Opening hours missing",
            category="attraction",
            lat=26.9,
            lng=75.8,
            tags={},
        )

    def test_places_api_uses_exact_tag_value(self):
        response = self.client.get(
            "/api/places",
            {"destination": "jaipur", "q": self.tagged_place.name},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["places"][0]["hours"],
            "Mo-Su 09:00-17:00",
        )

    def test_places_api_reports_when_hours_are_unavailable(self):
        response = self.client.get(
            "/api/places",
            {"destination": "jaipur", "q": self.untagged_place.name},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["places"][0]["hours"],
            "Opening hours not available",
        )


class PlaceHistoryAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.destination = Destination.objects.create(
            slug="varanasi",
            name="Varanasi",
            lat=25.3,
            lng=83.0,
            south=25.2,
            west=82.9,
            north=25.4,
            east=83.1,
        )
        cls.place_with_history = Place.objects.create(
            destination=cls.destination,
            osm_type="node",
            osm_id=301,
            name="History place",
            category="ghat",
            lat=25.3,
            lng=83.0,
            description="Existing imported description.",
            image_url="https://example.com/place.jpg",
            gallery_images=[{"url": "https://example.com/gallery.jpg"}],
            historical_info="Test history payload.",
            tags={"wheelchair": "yes"},
        )
        cls.place_without_history = Place.objects.create(
            destination=cls.destination,
            osm_type="node",
            osm_id=302,
            name="Place without history",
            category="restaurant",
            lat=25.31,
            lng=83.01,
            description="Another existing description.",
            tags={},
        )

    def test_places_api_includes_history_without_replacing_existing_fields(self):
        response = self.client.get(
            "/api/places",
            {"destination": self.destination.slug},
        )
        self.assertEqual(response.status_code, 200)
        places = {place["id"]: place for place in response.json()["places"]}

        with_history = places[self.place_with_history.id]
        self.assertEqual(
            with_history["historical_info"],
            "Test history payload.",
        )
        self.assertEqual(with_history["description"], "Existing imported description.")
        self.assertEqual(with_history["image"], "https://example.com/place.jpg")
        self.assertEqual(
            with_history["gallery"],
            [{"url": "https://example.com/gallery.jpg"}],
        )

        without_history = places[self.place_without_history.id]
        self.assertEqual(without_history["historical_info"], "")
        self.assertEqual(
            without_history["description"],
            "Another existing description.",
        )

    def test_historical_info_defaults_to_empty_and_is_editable_in_admin(self):
        place = Place.objects.create(
            destination=self.destination,
            osm_type="node",
            osm_id=303,
            name="New place",
            category="attraction",
            lat=25.32,
            lng=83.02,
        )
        self.assertEqual(place.historical_info, "")

        from .admin import PlaceAdmin

        self.assertIn("historical_info", PlaceAdmin.fields)

    def test_existing_apis_continue_to_serialize_places(self):
        recommendations = self.client.post(
            "/api/recommend",
            data='{"destination":"varanasi","interests":["spiritual"]}',
            content_type="application/json",
        )
        self.assertEqual(recommendations.status_code, 200)
        self.assertEqual(
            recommendations.json()["sights"][0]["historical_info"],
            "Test history payload.",
        )

        itinerary = self.client.post(
            "/api/itinerary",
            data=(
                '{"destination":"varanasi","days":1,'
                f'"place_ids":[{self.place_with_history.id}]}}'
            ),
            content_type="application/json",
        )
        self.assertEqual(itinerary.status_code, 200)
        itinerary_places = [
            place
            for day in itinerary.json()["days"]
            for place in day["places"]
        ]
        self.assertEqual(
            next(
                place["historical_info"]
                for place in itinerary_places
                if place["id"] == self.place_with_history.id
            ),
            "Test history payload.",
        )

        self.assertEqual(
            self.client.post(
                "/api/budget",
                data='{"destination":"varanasi","days":2,"travelers":2}',
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/destinations").status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/geocode").json(),
            {"results": []},
        )

        accessibility = self.client.get(
            "/api/accessibility",
            {"destination": self.destination.slug},
        )
        self.assertEqual(accessibility.status_code, 200)
        wheelchair_place = next(
            place
            for place in accessibility.json()["results"]
            if place["id"] == self.place_with_history.id
        )
        self.assertEqual(wheelchair_place["wheelchair_status"], "yes")
