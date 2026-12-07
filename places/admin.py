from django.contrib import admin
from .models import Destination, Place

admin.site.register(Destination)

@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin):
    fields = (
        "destination",
        "osm_type",
        "osm_id",
        "name",
        "category",
        "lat",
        "lng",
        "cuisine",
        "opening_hours",
        "website",
        "description",
        "historical_info",
        "image_url",
        "gallery_images",
        "wikidata",
        "sitelinks",
        "tags",
        "gem_score",
        "is_hidden_gem",
        "gem_reason",
    )
    list_display = ("name", "category", "is_hidden_gem", "gem_score", "sitelinks")
    list_filter = ("category", "is_hidden_gem")
    search_fields = ("name",)
