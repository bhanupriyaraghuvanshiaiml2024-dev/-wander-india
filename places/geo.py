import math


def haversine(lat1, lng1, lat2, lng2):
    """Straight-line distance in km."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def kmeans(pts, k, iters=15):
    """Tiny deterministic k-means (farthest-first init). Returns lists of point indices."""
    cent = [pts[0]]
    while len(cent) < k:
        cent.append(max(pts, key=lambda p: min((p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 for c in cent)))
    groups = []
    for _ in range(iters):
        groups = [[] for _ in cent]
        for i, p in enumerate(pts):
            j = min(range(len(cent)), key=lambda j: (p[0] - cent[j][0]) ** 2 + (p[1] - cent[j][1]) ** 2)
            groups[j].append(i)
        new = [(sum(pts[i][0] for i in g) / len(g), sum(pts[i][1] for i in g) / len(g)) if g else cent[j]
               for j, g in enumerate(groups)]
        if new == cent:
            break
        cent = new
    return groups
