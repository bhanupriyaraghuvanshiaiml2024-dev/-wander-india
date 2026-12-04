from django.contrib import admin
from .models import Destination, Place

admin.site.register(Destination)

@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "is_hidden_gem", "gem_score", "sitelinks")
    list_filter = ("category", "is_hidden_gem")
    search_fields = ("name",)
