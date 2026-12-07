from django.db import models


class Destination(models.Model):
    """One row per supported destination. Add a row + run `ingest` to support a new one."""
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=100)
    lat = models.FloatField()
    lng = models.FloatField()
    south = models.FloatField()
    west = models.FloatField()
    north = models.FloatField()
    east = models.FloatField()
    style = models.CharField(max_length=20, default="leisure")  # "traditional" or "leisure"
    tagline = models.CharField(max_length=160, blank=True)

    def __str__(self):
        return self.name


class Place(models.Model):
    destination = models.ForeignKey(Destination, on_delete=models.CASCADE, related_name="places")
    osm_type = models.CharField(max_length=10)
    osm_id = models.BigIntegerField()
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=20, db_index=True)
    lat = models.FloatField()
    lng = models.FloatField()
    cuisine = models.CharField(max_length=200, blank=True)
    opening_hours = models.CharField(max_length=255, blank=True)
    website = models.URLField(max_length=500, blank=True)
    description = models.TextField(blank=True)
    image_url = models.URLField(max_length=700, blank=True)
    gallery_images = models.JSONField(default=list, blank=True)
    wikidata = models.CharField(max_length=20, blank=True)
    sitelinks = models.IntegerField(default=0)
    tags = models.JSONField(default=dict)
    gem_score = models.FloatField(default=0)
    is_hidden_gem = models.BooleanField(default=False, db_index=True)
    classification_locked = models.BooleanField(default=False, db_index=True)
    gem_reason = models.CharField(max_length=400, blank=True)

    class Meta:
        unique_together = ("osm_type", "osm_id")

    def __str__(self):
        return self.name
