from django.contrib import admin
from .models import Destination, Place


@admin.register(Destination)
class DestinationAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    search_fields = ("name", "slug")


@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "destination",
        "category",
        "classification",
        "is_hidden_gem",
        "classification_locked",
        "gem_score",
        "sitelinks",
    )

    list_filter = (
        "destination",
        "category",
        "is_hidden_gem",
        "classification_locked",
    )

    search_fields = ("name", "wikidata")
    list_editable = ("is_hidden_gem", "classification_locked")
    list_per_page = 50
    ordering = ("destination__name", "name")

    @admin.display(description="Classification")
    def classification(self, obj):
        return "Hidden Gem" if obj.is_hidden_gem else "Popular Place"

    actions = ("lock_classification", "unlock_classification")

    @admin.action(description="Lock selected classifications")
    def lock_classification(self, request, queryset):
        updated = queryset.update(classification_locked=True)
        self.message_user(request, f"{updated} classifications locked.")

    @admin.action(description="Unlock selected classifications")
    def unlock_classification(self, request, queryset):
        updated = queryset.update(classification_locked=False)
        self.message_user(request, f"{updated} classifications unlocked.")
