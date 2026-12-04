"""Group chosen places into days by proximity (k-means). Order inside a day is nearest-neighbour, not an optimised route."""
from .geo import haversine, kmeans
from .scoring import FOOD


def _order(c):
    cx = sum(p.lat for p in c) / len(c)
    cy = sum(p.lng for p in c) / len(c)
    cur = max(c, key=lambda p: haversine(cx, cy, p.lat, p.lng))
    left, out = [p for p in c if p is not cur], [cur]
    while left:
        cur = min(left, key=lambda p: haversine(out[-1].lat, out[-1].lng, p.lat, p.lng))
        left.remove(cur)
        out.append(cur)
    return out


def plan(chosen, food_pool, days):
    sights = [p for p in chosen if p.category not in FOOD]
    foods = [p for p in chosen if p.category in FOOD]
    base = sights or foods
    k = max(1, min(days, len(base)))
    groups = kmeans([(p.lat, p.lng) for p in base], k)
    clusters = [[base[i] for i in g] for g in groups if g]
    if sights:
        cents = [(sum(p.lat for p in c) / len(c), sum(p.lng for p in c) / len(c)) for c in clusters]
        for f in foods:
            j = min(range(len(cents)), key=lambda j: haversine(cents[j][0], cents[j][1], f.lat, f.lng))
            clusters[j].append(f)
    used = {p.id for p in chosen}
    result = []
    for c in clusters:
        c = _order(c)
        cx = sum(p.lat for p in c) / len(c)
        cy = sum(p.lng for p in c) / len(c)
        entries = [(p, False) for p in c]
        have = sum(1 for p in c if p.category in FOOD)
        if have < 2:
            cands = sorted((f for f in food_pool if f.id not in used),
                           key=lambda f: haversine(cx, cy, f.lat, f.lng) - (0.8 if f.is_hidden_gem else 0))[:2 - have]
            for f in cands:
                used.add(f.id)
                entries.append((f, True))
        km = sum(haversine(a[0].lat, a[0].lng, b[0].lat, b[0].lng) for a, b in zip(entries, entries[1:]))
        result.append({"places": entries, "km": round(km, 1)})
    return result
