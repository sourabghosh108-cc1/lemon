import re

DOMAIN_KEYWORDS = {
    "mathematics": [
        "math", "equation", "solve", "calculate", "algebra",
        "calculus", "integral", "derivative", "geometry", "probability"
    ],
    "astrology": [
        "astrology", "horoscope", "zodiac", "kundali", "rashi",
        "nakshatra", "planet", "birth chart"
    ],
    "health": [
        "health", "symptom", "medicine", "medication",
        "sleep", "fitness", "nutrition", "heart rate"
    ],
    "coding": [
        "code", "python", "program", "debug",
        "script", "function", "api", "error"
    ],
    "research": [
        "research", "browse", "search", "latest",
        "source", "compare", "investigate"
    ],
    "education": [
        "teach", "explain", "lesson", "study",
        "learn", "homework", "course"
    ],
    "productivity": [
        "calendar", "schedule", "reminder",
        "email", "meeting", "organize"
    ]
}


def classify(text):
    query = text.lower()
    scores = {}
    for domain, keywords in DOMAIN_KEYWORDS.items():
        score = sum(1 for keyword in keywords if keyword in query)
        if score:
            scores[domain] = score
    domain = max(scores, key=scores.get) if scores else "general"

    action = "answer"
    if re.search(
        r"\b(remember that|remember this|save this|save that|keep in memory)\b",
        query
    ):
        action = "memory_save"
    elif re.search(
        r"\b(show my memory|what do you remember|list memories)\b",
        query
    ):
        action = "memory_show"
    elif re.search(
        r"\b(forget this|forget that|delete memory)\b",
        query
    ):
        action = "memory_delete_help"

    return {"action": action, "domain": domain, "scores": scores}
