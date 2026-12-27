"""Diet, allergy and distance rules. Everything that must never go wrong lives here."""

import math
import re

# average position of each city's restaurants in the dataset, used as the user's location
CITY_CENTRES = {
    "Bengaluru": (12.9680, 77.5871),
    "Mumbai": (19.0590, 72.8782),
    "Delhi": (28.6225, 77.2146),
    "Hyderabad": (17.3892, 78.4804),
    "Pune": (18.5116, 73.8745),
    "Chennai": (13.0689, 80.2747),
}
CITY_ALIASES = {"bangalore": "Bengaluru", "new delhi": "Delhi", "bombay": "Mumbai", "madras": "Chennai"}

ALLERGEN_WORDS = {
    "dairy": ["dairy", "milk", "lactose", "paneer", "cheese", "doodh"],
    "gluten": ["gluten", "wheat", "maida"],
    "soy": ["soy", "soya"],
    "peanut": ["peanut", "groundnut", "moongfali", "mungfali"],
    "tree_nut": ["tree nut", "cashew", "almond", "walnut", "pistachio", "kaju", "badam"],
    "egg": ["egg", "anda"],
    "shellfish": ["shellfish", "prawn", "shrimp", "crab", "jhinga"],
    "fish": ["fish", "machli"],
}

DIET_ALIASES = {
    "vegetarian": "veg", "non-veg": "nonveg", "non_veg": "nonveg", "non veg": "nonveg",
    "egg": "eggetarian",
}

SPEED_KMPH = 25


def clean_city(value: str) -> str:
    key = str(value).strip().lower()
    for city in CITY_CENTRES:
        if city.lower() == key:
            return city
    if key in CITY_ALIASES:
        return CITY_ALIASES[key]
    raise ValueError(f"Twiggy delivers only in {', '.join(CITY_CENTRES)}")


def clean_diet(value: str) -> str:
    key = str(value).strip().lower()
    return DIET_ALIASES.get(key, key)


def clean_allergens(values: list[str]) -> list[str]:
    """Map words like 'milk' to the dataset's names. Refuse words we cannot check."""
    found = set()
    for value in values:
        key = str(value).strip().lower().replace("_", " ").replace("-", " ")
        if key in ("nut", "nuts"):
            found |= {"peanut", "tree_nut"}
            continue
        singular = key.removesuffix("s")
        for allergen, words in ALLERGEN_WORDS.items():
            if key in words or singular in words:
                found.add(allergen)
                break
        else:
            raise ValueError(f"We have no data on '{value}'. We can check: {', '.join(ALLERGEN_WORDS)}")
    return sorted(found)


def allergens_mentioned(text: str) -> list[str]:
    """Allergens a chat message asks to avoid, like 'no peanuts' or 'allergic to soy'."""
    text = text.lower().replace("-", " ")
    before = r"(?:no|without|avoid|allergic to|allergy to|bina)\s+(?:any\s+)?"
    after = r"\s+(?:free|allergy|ke bina|nahi|nahin|mat)\b"
    found = set()
    for allergen, words in {**ALLERGEN_WORDS, "nuts": ["nut"]}.items():
        any_word = "(?:" + "|".join(words) + ")s?"
        if re.search(rf"\b{before}{any_word}\b|\b{any_word}{after}", text):
            found |= {"peanut", "tree_nut"} if allergen == "nuts" else {allergen}
    return sorted(found)


def why_blocked(diet: str, allergens: list[str], dish) -> str | None:
    """The reason this dish is not allowed, or None if it is fine."""
    contains = set(dish.allergens)
    if re.search(r"\bfish\b", dish.name.lower()):
        contains.add("fish")  # the dataset has no fish allergen, so go by the name

    clash = sorted(contains & set(allergens))
    if clash:
        return f"contains {', '.join(clash)}"
    if diet == "veg" and dish.veg_type != "veg":
        return "not vegetarian"
    if diet == "jain" and not (dish.jain_friendly and dish.veg_type == "veg"):
        return "not Jain-friendly"
    if diet == "eggetarian" and dish.veg_type == "nonveg":
        return "contains meat or fish"
    return None


def distance_km(lat1, lng1, lat2, lng2) -> float:
    """Straight line distance (haversine)."""
    lat1, lng1, lat2, lng2 = map(math.radians, (lat1, lng1, lat2, lng2))
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def travel_minutes(km: float) -> int:
    return math.ceil(km / SPEED_KMPH * 60)
