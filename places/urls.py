from django.urls import path
from . import views

urlpatterns = [
    path("", views.index),
    path("api/destinations", views.api_destinations),
    path("api/places", views.api_places),
    path("api/accessibility", views.api_accessibility),
    path("api/geocode", views.api_geocode),
    path("api/recommend", views.api_recommend),
    path("api/itinerary", views.api_itinerary),
    path("api/budget", views.api_budget),
]
