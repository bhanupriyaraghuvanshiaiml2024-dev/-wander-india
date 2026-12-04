"""Rule-based ESTIMATES (INR). Base rates are Goa-like; each destination scales them with a rough multiplier.
These are assumptions, not verified or live prices."""
import math

RATES = {  # stay = per room per night (2 people); others = per person per day
    "budget": {"stay": 900, "food": 450, "transport": 350, "activities": 300},
    "mid": {"stay": 2800, "food": 1000, "transport": 800, "activities": 800},
    "premium": {"stay": 7000, "food": 2200, "transport": 1800, "activities": 2000},
}
# Rough cost-of-travel multipliers per destination (our assumption, not measured data).
MULT = {"goa": 1.0, "varanasi": 0.8, "jaipur": 0.9, "amritsar": 0.8, "manali": 1.0}
NAMES = {"budget": "Budget", "mid": "Comfortable", "premium": "Premium"}


def _calc(level, days, travelers, mult=1.0):
    r = {k: v * mult for k, v in RATES[level].items()}
    nights, rooms = max(days - 1, 0), math.ceil(travelers / 2)
    raw = {"Accommodation": r["stay"] * nights * rooms, "Food": r["food"] * days * travelers,
           "Local transport": r["transport"] * days * travelers, "Activities": r["activities"] * days * travelers}
    items = {k: {"estimate": v, "low": round(v * 0.8, -1), "high": round(v * 1.25, -1)} for k, v in raw.items()}
    total = sum(raw.values())
    return items, {"estimate": total, "low": round(total * 0.8, -1), "high": round(total * 1.25, -1)}


def estimate(days, travelers, level="mid", total_budget=None, dest="goa", dest_name="this destination"):
    mult = MULT.get(dest, 1.0)
    if level not in RATES:
        level = "auto"
    if level == "auto":
        level = "mid"
        if total_budget:
            fits = [lv for lv in ("premium", "mid", "budget") if _calc(lv, days, travelers, mult)[1]["estimate"] <= total_budget]
            level = fits[0] if fits else "budget"
    items, total = _calc(level, days, travelers, mult)
    fit = None
    if total_budget:
        fit = "within" if total_budget >= total["high"] else "tight" if total_budget >= total["estimate"] else "over"
    return {"level": level, "level_name": NAMES[level], "items": items, "total": total, "fit": fit,
            "total_budget": total_budget, "currency": "INR", "verified": False,
            "note": f"Rough estimate for {dest_name} from typical Indian travel price ranges. These are not verified or live prices."}
