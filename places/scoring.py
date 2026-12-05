"""Category mapping and the transparent hidden-gem score.

Hidden gem = interesting kind of place (interest) + little documentation in open data (popularity proxy).
The proxy is the number of Wikipedia language editions (via Wikidata); it is an estimate, not visitor counts.
"""
from .models import Place

FOOD = {"restaurant", "cafe", "street_food"}
BASE = {"ghat": 3.0, "temple": 2.5, "waterfall": 3.0, "fort": 3.0, "viewpoint": 2.5, "nature": 2.5, "heritage": 2.5, "beach": 2.0, "attraction": 2.0}


def categorize(t):
    name_words = str(t.get("name", "")).lower().replace("-", " ").split()
    if "ghat" in name_words:
        return "ghat"
    if t.get("natural") == "beach": return "beach"
    if t.get("waterway") == "waterfall": return "waterfall"
    h = t.get("historic")
    if h in ("fort", "castle"): return "fort"
    if h in ("ruins", "monument", "archaeological_site", "palace", "city_gate", "temple"): return "heritage"
    if t.get("man_made") == "pier" and "ghat" in str(t.get("name", "")).lower(): return "ghat"
    if t.get("amenity") == "place_of_worship": return "temple"
    if t.get("tourism") == "viewpoint": return "viewpoint"
    if t.get("leisure") == "nature_reserve": return "nature"
    if t.get("tourism") == "attraction": return "attraction"
    a = t.get("amenity")
    return {"restaurant": "restaurant", "cafe": "cafe", "fast_food": "street_food", "marketplace": "market"}.get(a)


def score_place(p):
    t = p.tags or {}
    p.gem_reason = ""
    if p.category in FOOD:
        chain = t.get("brand") or t.get("brand:wikidata") or p.wikidata
        p.is_hidden_gem = not chain
        p.gem_score = 0.0 if chain else 1.0
        if not chain:
            p.gem_reason = "Independent local spot: no chain brand and no Wikipedia/Wikidata entry in open data."
        return
    if p.category == "market":
        p.is_hidden_gem, p.gem_score = False, 0.0
        return
    interest = BASE.get(p.category, 2.0) + min(len(t), 12) * 0.1
    pop = p.sitelinks + (3 if p.wikidata else 0)
    p.gem_score = round(interest / (1 + pop), 3)
    p.is_hidden_gem = pop < 6
    kind = p.category.replace("_", " ")
    if p.is_hidden_gem:
        cover = "no Wikipedia/Wikidata entry" if not p.wikidata else f"only {p.sitelinks} Wikipedia language edition(s)"
        p.gem_reason = (f"Mapped in OpenStreetMap as a {kind} with {cover}, so it is likely less visited. "
                        "(Estimated from open data, not visitor counts.)")
    else:
        p.gem_reason = f"Well-known {kind}: documented in {p.sitelinks} Wikipedia language editions."


def apply_scores(dest):
    ps = list(Place.objects.filter(destination=dest))
    for p in ps:
        score_place(p)
    Place.objects.bulk_update(ps, ["gem_score", "is_hidden_gem", "gem_reason"])
    return len(ps)
