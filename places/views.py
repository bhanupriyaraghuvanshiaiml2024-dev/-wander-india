import json

import requests
from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Lower, Trim
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import budget, itinerary, recommender
from .geo import haversine
from .models import Destination, Place
from .scoring import FOOD

UA = {"User-Agent": "SmartTravelDiscovery/1.0 (college project)"}

def index(request):
    return render(request, "index.html")

def _origin(src):
    try:
        return float(src.get("lat")), float(src.get("lng"))
    except (TypeError, ValueError):
        return None


def _json(request):
    try:
        return json.loads(request.body or "{}")
    except ValueError:
        return {}

def serialize(p, origin=None):
    tags = p.tags or {}

    address_parts = [
        tags.get("addr:full"),
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:suburb"),
        tags.get("addr:city"),
    ]

    address = ", ".join(
        dict.fromkeys(
            str(part).strip()
            for part in address_parts
            if part and str(part).strip()
        )
    )

    if not address:
        address = "Information not available"

    best_time = "Best time information currently unavailable."

    d = dict(
        id=p.id,
        name=p.name,
        category=p.category,
        lat=p.lat,
        lng=p.lng,
        cuisine=p.cuisine,
        hours=p.opening_hours,
        website=p.website,
        description=p.description or "Information not available",
        image=p.image_url,
        gallery=p.gallery_images or [],
        address=address,
        best_time=best_time,
        hidden_gem=p.is_hidden_gem,
        place_type="Hidden Gem" if p.is_hidden_gem else "Popular Place",
        why=p.gem_reason,
        source_url=f"https://www.openstreetmap.org/{p.osm_type}/{p.osm_id}",
    )

    if origin:
        d["distance_km"] = round(
            haversine(origin[0], origin[1], p.lat, p.lng),
            1
        )

    return d

     

ACCESSIBILITY_FILTER_VALUES = {
    "wheelchair": {"yes", "no", "limited", "unknown"},
}
ACCESSIBILITY_KNOWN_VALUES = {
    "wheelchair": {"yes", "no", "limited"},
}
ACCESSIBILITY_PAGE_SIZE = 30
ACCESSIBILITY_MAX_PAGE_SIZE = 100


def _wheelchair_status(value):
    if not isinstance(value, str):
        return "unknown"
    normalized = value.strip().casefold()
    return normalized if normalized in ACCESSIBILITY_KNOWN_VALUES["wheelchair"] else "unknown"


def _filter_accessibility_status(places, annotation, status, known_values):
    if status == "unknown":
        return places.filter(
            Q(**{f"{annotation}__isnull": True})
            | ~Q(**{f"{annotation}__in": known_values})
        )
    return places.filter(**{annotation: status})


def _serialize_accessibility_place(place):
    tags = place.tags if isinstance(place.tags, dict) else {}
    return {
        "id": place.id,
        "name": place.name,
        "category": place.category,
        "source_url": f"https://www.openstreetmap.org/{place.osm_type}/{place.osm_id}",
        "wheelchair_status": _wheelchair_status(tags.get("wheelchair")),
    }


@require_GET
def api_accessibility(request):
    params = request.GET
    destination = (params.get("destination") or "goa").strip()
    wheelchair = params.get("wheelchair", "").strip().casefold()
    if wheelchair and wheelchair not in ACCESSIBILITY_FILTER_VALUES["wheelchair"]:
        return JsonResponse({"error": "Invalid wheelchair filter."}, status=400)

    try:
        page_number = int(params.get("page", "1"))
        page_size = int(params.get("page_size", str(ACCESSIBILITY_PAGE_SIZE)))
    except (TypeError, ValueError):
        return JsonResponse(
            {"error": "Page and page_size must be positive integers."},
            status=400,
        )
    if page_number < 1 or page_size < 1:
        return JsonResponse(
            {"error": "Page and page_size must be positive integers."},
            status=400,
        )
    page_size = min(page_size, ACCESSIBILITY_MAX_PAGE_SIZE)

    places = Place.objects.filter(destination__slug=destination)
    if params.get("q", "").strip():
        places = places.filter(name__icontains=params["q"].strip())
    if wheelchair:
        annotation = "_wheelchair_value"
        places = places.annotate(**{
            annotation: Lower(Trim(KeyTextTransform("wheelchair", "tags")))
        })
        places = _filter_accessibility_status(
            places,
            annotation,
            wheelchair,
            ACCESSIBILITY_KNOWN_VALUES["wheelchair"],
        )

    paginator = Paginator(places.order_by("id"), page_size)
    if page_number > paginator.num_pages:
        return JsonResponse({"error": "Page does not exist."}, status=404)
    page = paginator.page(page_number)
    return JsonResponse({
        "results": [_serialize_accessibility_place(place) for place in page.object_list],
        "pagination": {
            "page": page.number,
            "page_size": page_size,
            "total": paginator.count,
            "pages": paginator.num_pages,
            "has_next": page.has_next(),
            "has_previous": page.has_previous(),
        },
    })


def api_destinations(request):
    return JsonResponse({"destinations": [
        dict(slug=d.slug, name=d.name, lat=d.lat, lng=d.lng, count=d.places.count(), style=d.style, tagline=d.tagline,
             bounds=[[d.south, d.west], [d.north, d.east]]) for d in Destination.objects.order_by("id")]})


def api_places(request):
    g = request.GET
    qs = Place.objects.filter(destination__slug=g.get("destination", "goa"))
    available_categories = list(
        qs.values_list("category", flat=True).distinct()
    )

    if g.get("category"):
        qs = qs.filter(category__in=g["category"].split(","))

    sightseeing_categories = [
        "ghat", "temple", "waterfall", "fort", "viewpoint",
        "nature", "heritage", "beach", "attraction",
    ]

    if g.get("gem") == "hidden":
        qs = qs.filter(
            is_hidden_gem=True,
            category__in=sightseeing_categories,
        )
    elif g.get("gem") == "popular":
        qs = qs.filter(
            is_hidden_gem=False,
            category__in=[
                "ghat", "temple", "waterfall", "fort", "viewpoint",
                "nature", "heritage", "beach", "attraction",
            ],
        )
    elif not g.get("category"):
        qs = qs.exclude(category__in=["restaurant", "cafe", "street_food", "market"])

    if g.get("q"):
        qs = qs.filter(name__icontains=g["q"])

    origin = _origin(g)
    data = [serialize(p, origin) for p in qs]

    if origin:
        data.sort(key=lambda d: d["distance_km"])

    return JsonResponse({
        "places": data,
        "available_categories": available_categories,
    })


def api_geocode(request):
    q = request.GET.get("q", "").strip()
    if not q:
        return JsonResponse({"results": []})
    try:
        r = requests.get("https://nominatim.openstreetmap.org/search", headers=UA, timeout=10,
                         params={"q": q, "format": "json", "limit": 5})
        r.raise_for_status()
        rows = r.json()
    except (requests.RequestException, ValueError):
        return JsonResponse({"error": "Place search is unavailable right now. Try again shortly."}, status=502)
    return JsonResponse({"results": [{"name": x["display_name"], "lat": float(x["lat"]), "lng": float(x["lon"])} for x in rows]})


@csrf_exempt
@require_POST
def api_recommend(request):
    b = _json(request)
    qs = Place.objects.filter(destination__slug=b.get("destination", "goa"))
    origin = _origin(b)
    sights, food = recommender.recommend(list(qs), b.get("interests", []), float(b.get("hidden_pref", 0.5)))
    pack = lambda rows: [dict(serialize(p, origin), score=round(s, 2), reasons=w) for p, s, w in rows]
    return JsonResponse({"sights": pack(sights), "food": pack(food)})


@csrf_exempt
@require_POST
def api_itinerary(request):
    b = _json(request)
    qs = Place.objects.filter(destination__slug=b.get("destination", "goa"))
    days = max(1, min(int(b.get("days", 2) or 2), 10))
    chosen = list(qs.filter(id__in=b.get("place_ids", [])))
    if not chosen:
        return JsonResponse({"days": []})
    plan = itinerary.plan(chosen, list(qs.filter(category__in=FOOD)), days)
    return JsonResponse({"days": [dict(day=i + 1, km=d["km"], places=[dict(serialize(p), suggested=s) for p, s in d["places"]])
                                  for i, d in enumerate(plan)]})


@csrf_exempt
@require_POST
def api_budget(request):
    b = _json(request)
    try:
        days = max(1, min(int(b.get("days", 3)), 30))
        travelers = max(1, min(int(b.get("travelers", 2)), 20))
        total = float(b["total_budget"]) if b.get("total_budget") else None
    except (TypeError, ValueError):
        return JsonResponse({"error": "Please enter valid numbers."}, status=400)
    slug = b.get("destination", "goa")
    d = Destination.objects.filter(slug=slug).first()
    return JsonResponse(budget.estimate(days, travelers, b.get("level", "mid"), total, slug, d.name if d else slug))
