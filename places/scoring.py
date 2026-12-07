"""Two-label classification for sightseeing destinations."""

from .models import Place

FOOD = {"restaurant", "cafe", "street_food"}
NON_SIGHTSEEING = FOOD | {"market"}

GEM_CATEGORIES = {
    "ghat", "temple", "waterfall", "fort", "viewpoint",
    "nature", "heritage", "beach", "attraction",
}

BASE = {
    "ghat": 3.0,
    "temple": 2.5,
    "waterfall": 3.0,
    "fort": 3.0,
    "viewpoint": 2.5,
    "nature": 2.5,
    "heritage": 2.5,
    "beach": 2.0,
    "attraction": 2.0,
}

def categorize(t):
    name_words = str(t.get("name", "")).lower().replace("-", " ").split()

    if "ghat" in name_words:
        return "ghat"
    if t.get("natural") == "beach":
        return "beach"
    if t.get("waterway") == "waterfall":
        return "waterfall"

    historic = t.get("historic")
    if historic in ("fort", "castle"):
        return "fort"
    if historic == "temple":
        return "temple"
    if historic in ("ruins", "monument", "archaeological_site", "palace", "city_gate"):
        return "heritage"

    if t.get("amenity") == "place_of_worship":
        return "temple"
    if t.get("tourism") == "viewpoint":
        return "viewpoint"
    if t.get("leisure") == "nature_reserve":
        return "nature"
    if t.get("tourism") == "attraction":
        return "attraction"

    return {
        "restaurant": "restaurant",
        "cafe": "cafe",
        "fast_food": "street_food",
        "marketplace": "market",
    }.get(t.get("amenity"))


def score_place(p):
    tags = p.tags or {}
    category = p.category
    sitelinks = max(0, p.sitelinks or 0)

    # Food businesses and markets are never Hidden Gems.
    if category in NON_SIGHTSEEING:
        p.is_hidden_gem = False
        p.gem_score = 0.0
        p.gem_reason = "Food and market listings are shown separately from sightseeing classifications."
        return

    # Only sightseeing categories can receive either sightseeing label.
    if category not in GEM_CATEGORIES:
        p.is_hidden_gem = False
        p.gem_score = 0.0
        p.gem_reason = "This listing is outside the sightseeing classification."
        return

    has_wikipedia = bool(tags.get("wikipedia"))
    has_strong_documentation = has_wikipedia or sitelinks >= 6

    distinctive = (
        tags.get("historic") in {
            "fort", "castle", "ruins", "monument",
            "archaeological_site", "memorial",
        }
        or tags.get("heritage") not in (None, "", "no", "0")
        or tags.get("site") in {"archaeological", "fortification"}
        or tags.get("waterway") == "waterfall"
        or tags.get("leisure") == "nature_reserve"
        or tags.get("boundary") == "protected_area"
        or tags.get("natural") in {"waterfall", "cave", "hot_spring"}
    )

    if has_strong_documentation:
        p.is_hidden_gem = False
        p.gem_score = round(1 / (1 + sitelinks), 3)
        p.gem_reason = (
            "Strong Wikipedia documentation suggests wider recognition. "
            "This is an online-documentation proxy, not visitor data."
        )
    elif distinctive:
        p.is_hidden_gem = True
        p.gem_score = round(BASE.get(category, 2.0) / (1 + sitelinks), 3)
        p.gem_reason = (
            "Distinctive heritage or natural features with limited "
            "Wikipedia documentation. Local significance still needs review."
        )
    else:
        p.is_hidden_gem = False
        p.gem_score = 0.0
        p.gem_reason = (
            "Not enough evidence to verify Hidden Gem status. "
            "Manual review recommended."
        )


def apply_scores(dest):
    places = list(Place.objects.filter(destination=dest))

    for place in places:
        if not place.classification_locked:
            score_place(place)

    unlocked = [p for p in places if not p.classification_locked]

    Place.objects.bulk_update(
        unlocked,
        ["gem_score", "is_hidden_gem", "gem_reason"]
    )

    return len(unlocked)
