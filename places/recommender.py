
"""Content-based recommender: user interests -> category weights, blended with hidden-gem preference."""
from .scoring import FOOD

INTEREST_CATS = {
    "nature": ["waterfall", "nature", "viewpoint"],
    "adventure": ["waterfall", "nature", "beach", "viewpoint"],
    "history": ["fort", "heritage", "temple"],
    "culture": ["heritage", "attraction", "market", "temple", "ghat"],
    "spiritual": ["temple", "ghat"],
    "beaches": ["beach"],
    "food": ["restaurant", "cafe", "street_food"],
    "shopping": ["market"],
}


def recommend(places, interests, hidden_pref=0.5, n_sights=12, n_food=6):
    want = {}
    for i in interests:
        for c in INTEREST_CATS.get(i, []):
            want[c] = want.get(c, 0) + 1
    if not want:
        return [], []

    top = max(want.values())
    gmax = max([p.gem_score for p in places if p.category not in FOOD] or [1]) or 1
    scored = []

    for p in places:
        match = want.get(p.category, 0) / top
        if match == 0:
            continue

        gem_fit = hidden_pref if p.is_hidden_gem else (1 - hidden_pref)
        richness = 0.5 * bool(p.description) + 0.5 * bool(p.image_url)
        s = 0.55 * match + 0.3 * gem_fit + 0.1 * min(p.gem_score / gmax, 1) * hidden_pref + 0.05 * richness

        why = [
            f"Matches your interest in {i}"
            for i in interests
            if p.category in INTEREST_CATS.get(i, [])
        ]
        if p.is_hidden_gem:
            why.append("Hidden gem")

        scored.append((p, s, why))

    scored.sort(key=lambda x: -x[1])

    return (
        [x for x in scored if x[0].category not in FOOD][:n_sights],
        [x for x in scored if x[0].category in FOOD][:n_food]
    )
