
"""Content-based recommender: strict interest matching with hidden-gem ranking."""

from .scoring import FOOD

INTEREST_CATS = {
    "nature": ["waterfall", "nature", "viewpoint"],
    "adventure": ["waterfall", "nature", "beach", "viewpoint"],
    "history": ["fort", "heritage"],
    "culture": ["heritage", "attraction", "market"],
    "spiritual": ["temple", "ghat"],
    "beaches": ["beach"],
    "food": ["restaurant", "cafe", "street_food"],
    "shopping": ["market"],
}


def recommend(places, interests, hidden_pref=0.5, n_sights=12, n_food=6):
    want = {}

    for interest in interests:
        for category in INTEREST_CATS.get(interest, []):
            want[category] = want.get(category, 0) + 1

    if not want:
        return [], []

    top = max(want.values())
    gem_scores = [
        p.gem_score for p in places
        if p.category not in FOOD
    ]
    gmax = max(gem_scores or [1]) or 1

    scored = []

    for place in places:
        match = want.get(place.category, 0) / top

        # Strict category matching: unrelated places are excluded.
        if match <= 0:
            continue

        gem_fit = (
            hidden_pref if place.is_hidden_gem
            else 1 - hidden_pref
        )

        richness = (
            0.5 * bool(place.description)
            + 0.5 * bool(place.image_url)
        )

        score = (
            0.55 * match
            + 0.30 * gem_fit
            + 0.10 * min(place.gem_score / gmax, 1) * hidden_pref
            + 0.05 * richness
        )

        reasons = [
            f"Matches your interest in {interest}"
            for interest in interests
            if place.category in INTEREST_CATS.get(interest, [])
        ]

        if place.is_hidden_gem:
            reasons.append("Hidden gem")

        scored.append((place, score, reasons))

    scored.sort(key=lambda item: item[1], reverse=True)

    sights = [
        item for item in scored
        if item[0].category not in FOOD
    ][:n_sights]

    food = [
        item for item in scored
        if item[0].category in FOOD
    ][:n_food]

    return sights, food
