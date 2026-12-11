"""
NEEDLE RESEARCH ENGINE v3.0

Features:
- Web research using DDGS
- Webpage crawling and extraction
- SQLite search cache and local knowledge base
- Evidence extraction and ranking
- Descriptive research answers with sources
- Comparisons
- Claim verification
- Safe calculator
- Unit conversion
- Statistical analysis
- Live weather and 7-day forecast using Open-Meteo
- Conversation history
- Command-line interface

Weather uses Open-Meteo's public API.
No paid API key required.
"""

from __future__ import annotations

import ast
import json
import math
import operator
import re
import sqlite3
import statistics
import time

from collections import deque
from urllib.parse import urlparse

import requests

from bs4 import BeautifulSoup
from ddgs import DDGS


# ============================================================
# CONFIGURATION
# ============================================================

APP_NAME = "NEEDLE"
VERSION = "3.0"

DATABASE = "needle.db"

MAX_SEARCH_RESULTS = 10
MAX_CRAWL_PAGES = 5
MAX_PAGE_CHARS = 15000

HISTORY = deque(maxlen=10)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 "
        "(Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 "
        "(KHTML, like Gecko) "
        "Chrome/120.0 Safari/537.36"
    )
}


# ============================================================
# DATABASE
# ============================================================

def database():

    connection = sqlite3.connect(DATABASE)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS cache (
            query TEXT PRIMARY KEY,
            data TEXT,
            created REAL
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS knowledge (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            url TEXT UNIQUE,
            content TEXT,
            created REAL
        )
    """)

    connection.commit()

    return connection


def cache_get(query):

    connection = database()

    row = connection.execute(
        "SELECT data, created FROM cache WHERE query=?",
        (query.lower().strip(),)
    ).fetchone()

    connection.close()

    if not row:
        return None

    data, created = row

    # Cache expires after 30 minutes.
    if time.time() - created > 1800:
        return None

    try:
        return json.loads(data)
    except Exception:
        return None


def cache_set(query, data):

    connection = database()

    connection.execute("""
        INSERT OR REPLACE INTO cache
        (query, data, created)
        VALUES (?, ?, ?)
    """, (
        query.lower().strip(),
        json.dumps(data),
        time.time()
    ))

    connection.commit()
    connection.close()


# ============================================================
# TEXT PROCESSING
# ============================================================

STOP_WORDS = {
    "the", "a", "an", "is", "are", "was", "were",
    "what", "why", "how", "who", "when", "where",
    "which", "does", "do", "did", "can", "could",
    "would", "should", "about", "for", "to", "of",
    "in", "on", "at", "and", "or", "with", "from",
    "by", "it", "this", "that", "these", "those",
    "please", "give", "show", "explain", "tell",
    "me", "find", "search"
}


def terms(text):

    words = re.findall(
        r"[a-zA-Z0-9][a-zA-Z0-9'-]*",
        str(text).lower()
    )

    return {
        word for word in words
        if len(word) > 2 and word not in STOP_WORDS
    }


def split_sentences(text):

    sentences = re.split(
        r"(?<=[.!?])\s+(?=[A-Z0-9])",
        str(text).strip()
    )

    return [
        sentence.strip()
        for sentence in sentences
        if len(sentence.strip()) > 30
    ]


def clean_text(text):

    text = re.sub(r"\s+", " ", str(text))

    return text.strip()


# ============================================================
# SOURCE QUALITY
# ============================================================

def source_quality(url):

    domain = urlparse(url).netloc.lower()

    if domain.endswith(".gov") or ".gov." in domain:
        return "Government source"

    if domain.endswith(".edu") or ".edu." in domain:
        return "Educational source"

    if domain.endswith(".ac.in"):
        return "Academic source"

    if domain.endswith(".gov.in"):
        return "Indian government source"

    if "wikipedia.org" in domain:
        return "Encyclopedia"

    return "Web source"


# ============================================================
# WEB SEARCH
# ============================================================

def search_web(query, limit=MAX_SEARCH_RESULTS):

    cached = cache_get(query)

    if cached is not None:
        return cached

    results = []

    try:

        raw_results = DDGS().text(
            query,
            max_results=limit
        )

        for item in raw_results:

            title = item.get("title", "Untitled source")

            url = (
                item.get("href")
                or item.get("url")
                or ""
            )

            snippet = (
                item.get("body")
                or item.get("snippet")
                or ""
            )

            if not url:
                continue

            results.append({
                "title": clean_text(title),
                "url": url.strip(),
                "snippet": clean_text(snippet),
                "quality": source_quality(url)
            })

    except Exception as error:

        print(
            "Search error:",
            type(error).__name__,
            str(error)
        )

    cache_set(query, results)

    return results


# ============================================================
# WEBPAGE CRAWLER
# ============================================================

def crawl_page(url):

    try:

        response = requests.get(
            url,
            headers=HEADERS,
            timeout=12
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        )

        if "text/html" not in content_type.lower():
            return ""

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

        for element in soup([
            "script",
            "style",
            "nav",
            "footer",
            "header",
            "aside",
            "noscript"
        ]):

            element.decompose()

        content = soup.get_text(
            separator=" ",
            strip=True
        )

        return clean_text(content)[:MAX_PAGE_CHARS]

    except requests.RequestException:
        return ""

    except Exception:
        return ""


# ============================================================
# LOCAL KNOWLEDGE BASE
# ============================================================

def save_knowledge(title, url, content):

    if not content:
        return

    connection = database()

    connection.execute("""
        INSERT OR REPLACE INTO knowledge
        (title, url, content, created)
        VALUES (?, ?, ?, ?)
    """, (
        title,
        url,
        content,
        time.time()
    ))

    connection.commit()
    connection.close()


def search_knowledge(query, limit=5):

    connection = database()

    rows = connection.execute("""
        SELECT title, url, content
        FROM knowledge
        ORDER BY created DESC
        LIMIT 100
    """).fetchall()

    connection.close()

    query_terms = terms(query)

    ranked = []

    for title, url, content in rows:

        content_terms = terms(
            title + " " + content
        )

        overlap = len(
            query_terms & content_terms
        )

        if overlap:

            score = overlap / max(
                1,
                len(query_terms)
            )

            ranked.append((
                score,
                title,
                url,
                content
            ))

    ranked.sort(
        key=lambda item: item[0],
        reverse=True
    )

    return ranked[:limit]


# ============================================================
# RESEARCH COLLECTION
# ============================================================

def collect_sources(query):

    sources = search_web(query)

    collected = []

    for source in sources[:MAX_CRAWL_PAGES]:

        content = crawl_page(
            source["url"]
        )

        if content:

            source["content"] = content

            save_knowledge(
                source["title"],
                source["url"],
                content
            )

        else:

            source["content"] = source["snippet"]

        collected.append(source)

    return collected


# ============================================================
# EVIDENCE EXTRACTION
# ============================================================

def rank_evidence(query, sources):

    query_terms = terms(query)

    ranked = []

    for source in sources:

        content = (
            source.get("content", "")
            or source.get("snippet", "")
        )

        sentences = split_sentences(content)

        for sentence in sentences:

            sentence_terms = terms(sentence)

            if not sentence_terms:
                continue

            overlap = len(
                query_terms & sentence_terms
            )

            coverage = overlap / max(
                1,
                len(query_terms)
            )

            density = overlap / max(
                1,
                len(sentence_terms)
            )

            score = (
                coverage * 0.7
                + density * 0.3
            )

            if score > 0:

                ranked.append({
                    "score": score,
                    "sentence": sentence,
                    "source": source
                })

    ranked.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    selected = []
    seen_terms = []

    for item in ranked:

        current = terms(
            item["sentence"]
        )

        duplicate = False

        for previous in seen_terms:

            similarity = len(
                current & previous
            ) / max(
                1,
                len(current | previous)
            )

            if similarity > 0.72:

                duplicate = True
                break

        if duplicate:
            continue

        selected.append(item)
        seen_terms.append(current)

        if len(selected) >= 6:
            break

    return selected


# ============================================================
# RESEARCH ANSWER FORMATTER
# ============================================================

def format_research(query, sources):

    if not sources:

        return (
            "No usable search results were found. "
            "Try changing the search query."
        )

    evidence = rank_evidence(
        query,
        sources
    )

    lines = []

    lines.append("RESEARCH OVERVIEW")
    lines.append("=" * 55)

    if evidence:

        overview = []

        for item in evidence[:3]:

            overview.append(
                item["sentence"]
            )

        lines.append(
            " ".join(overview)
        )

    else:

        lines.append(
            "Relevant sources were found, "
            "but no sufficiently relevant evidence "
            "sentences could be extracted."
        )

    lines.append("")
    lines.append("KEY FINDINGS")
    lines.append("=" * 55)

    for index, item in enumerate(
        evidence,
        start=1
    ):

        lines.append(
            f"{index}. {item['sentence']}"
        )

    lines.append("")
    lines.append("SOURCES")
    lines.append("=" * 55)

    seen = set()
    number = 1

    for source in sources:

        url = source["url"]

        if url in seen:
            continue

        seen.add(url)

        lines.append(
            f"[{number}] {source['title']}"
        )

        lines.append(
            f"    {url}"
        )

        lines.append(
            f"    Type: {source['quality']}"
        )

        number += 1

    lines.append("")
    lines.append(
        "Note: The overview is generated from retrieved "
        "evidence. It is not an independent factual "
        "verification or an LLM-generated synthesis."
    )

    return "\n".join(lines)


# ============================================================
# RESEARCH
# ============================================================

def research(query):

    print("\nResearching:", query)

    sources = collect_sources(query)

    # Include relevant local knowledge.
    local_results = search_knowledge(query)

    for score, title, url, content in local_results:

        if not any(
            source["url"] == url
            for source in sources
        ):

            sources.append({
                "title": title,
                "url": url,
                "snippet": content[:1000],
                "content": content,
                "quality": source_quality(url)
            })

    return format_research(
        query,
        sources
    )


# ============================================================
# COMPARISON
# ============================================================

def compare(query):

    match = re.search(
        r"(.+?)\s+(?:vs\.?|versus|compared with|compared to)\s+(.+)",
        query,
        re.IGNORECASE
    )

    if not match:

        return (
            "Comparison format not recognised. "
            "Try: Topic A vs Topic B"
        )

    first = match.group(1).strip()
    second = match.group(2).strip()

    print("\nResearching first subject...")
    first_sources = collect_sources(first)

    print("\nResearching second subject...")
    second_sources = collect_sources(second)

    first_answer = format_research(
        first,
        first_sources
    )

    second_answer = format_research(
        second,
        second_sources
    )

    return (
        "COMPARATIVE RESEARCH\n"
        + "=" * 55
        + "\n\n"
        + "SUBJECT A: "
        + first
        + "\n\n"
        + first_answer
        + "\n\n"
        + "=" * 55
        + "\n\n"
        + "SUBJECT B: "
        + second
        + "\n\n"
        + second_answer
    )


# ============================================================
# CLAIM VERIFICATION
# ============================================================

def verify_claim(query):

    claim = re.sub(
        r"^(verify|fact check|fact-check|check whether|is it true that)\s*",
        "",
        query,
        flags=re.IGNORECASE
    ).strip()

    sources = collect_sources(
        claim
    )

    if not sources:

        return (
            "VERIFICATION INCONCLUSIVE\n"
            "No relevant sources were found."
        )

    evidence = rank_evidence(
        claim,
        sources
    )

    output = [
        "CLAIM VERIFICATION",
        "=" * 55,
        f"Claim: {claim}",
        "",
        "RETRIEVED EVIDENCE"
    ]

    if evidence:

        for index, item in enumerate(
            evidence,
            start=1
        ):

            output.append(
                f"{index}. {item['sentence']}"
            )

    else:

        output.append(
            "No sufficiently relevant evidence extracted."
        )

    output.extend([
        "",
        "SOURCES"
    ])

    for source in sources:

        output.append(
            f"{source['title']}: {source['url']}"
        )

    output.extend([
        "",
        "STATUS: EVIDENCE REVIEW REQUIRED",
        "The search engine retrieves and ranks evidence. "
        "It does not independently establish truth."
    ])

    return "\n".join(output)


# ============================================================
# SAFE CALCULATOR
# ============================================================

OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
    ast.FloorDiv: operator.floordiv
}


def calculate(expression):

    expression = expression.replace(
        "×", "*"
    ).replace(
        "÷", "/"
    ).replace(
        "^", "**"
    )

    expression = expression.replace(
        ",", ""
    ).strip()

    if not re.fullmatch(
        r"[0-9+\-*/().%\s*]+",
        expression
    ):

        return (
            "Invalid mathematical expression. "
            "Use a numeric expression such as 25 * 15."
        )

    def evaluate(node):

        if isinstance(node, ast.Constant):

            if isinstance(
                node.value,
                (int, float)
            ):

                return node.value

            raise ValueError(
                "Only numbers are allowed."
            )

        if isinstance(node, ast.BinOp):

            operation = OPERATORS.get(
                type(node.op)
            )

            if operation is None:

                raise ValueError(
                    "Unsupported operator."
                )

            left = evaluate(node.left)
            right = evaluate(node.right)

            if isinstance(node.op, ast.Pow):

                if abs(right) > 1000:
                    raise ValueError(
                        "Exponent too large."
                    )

            result = operation(
                left,
                right
            )

            if not math.isfinite(result):

                raise ValueError(
                    "Result is not finite."
                )

            return result

        if isinstance(node, ast.UnaryOp):

            operation = OPERATORS.get(
                type(node.op)
            )

            if operation is None:
                raise ValueError(
                    "Unsupported unary operator."
                )

            return operation(
                evaluate(node.operand)
            )

        raise ValueError(
            "Invalid expression."
        )

    try:

        tree = ast.parse(
            expression,
            mode="eval"
        )

        result = evaluate(
            tree.body
        )

        return f"RESULT: {result}"

    except Exception as error:

        return (
            f"Calculation error: {error}"
        )


# ============================================================
# UNIT CONVERSION
# ============================================================

UNIT_GROUPS = {

    "length": {
        "mm": 0.001,
        "cm": 0.01,
        "m": 1,
        "km": 1000,
        "inch": 0.0254,
        "in": 0.0254,
        "ft": 0.3048,
        "mile": 1609.344
    },

    "mass": {
        "mg": 0.001,
        "g": 1,
        "kg": 1000,
        "tonne": 1000000,
        "lb": 453.59237,
        "pound": 453.59237
    },

    "time": {
        "second": 1,
        "seconds": 1,
        "sec": 1,
        "minute": 60,
        "minutes": 60,
        "hour": 3600,
        "hours": 3600,
        "day": 86400,
        "days": 86400
    },

    "volume": {
        "ml": 0.001,
        "l": 1,
        "liter": 1,
        "litre": 1,
        "m3": 1000,
        "gallon": 3.78541
    }
}


def convert_units(value, source, target):

    source = source.lower().strip()
    target = target.lower().strip()

    for group in UNIT_GROUPS.values():

        if (
            source in group
            and target in group
        ):

            base = value * group[source]

            result = base / group[target]

            return (
                f"{value} {source} = "
                f"{result:.8g} {target}"
            )

    return (
        "Unsupported conversion. "
        "Source and target must belong "
        "to the same supported unit category."
    )


def unit_conversion(query):

    match = re.search(
        r"(-?\d+(?:\.\d+)?)\s*([a-zA-Z0-9]+)\s+(?:to|in)\s+([a-zA-Z0-9]+)",
        query,
        re.IGNORECASE
    )

    if not match:

        return (
            "Use a format such as: "
            "10 km to m"
        )

    value = float(
        match.group(1)
    )

    source = match.group(2)
    target = match.group(3)

    return convert_units(
        value,
        source,
        target
    )


# ============================================================
# STATISTICAL ANALYSIS
# ============================================================

def analyze_data(query):

    numbers = re.findall(
        r"-?\d+(?:\.\d+)?",
        query
    )

    values = [
        float(number)
        for number in numbers
    ]

    if len(values) < 2:

        return (
            "Provide at least two numeric values."
        )

    return "\n".join([
        "STATISTICAL ANALYSIS",
        "=" * 40,
        f"Count: {len(values)}",
        f"Sum: {sum(values)}",
        f"Mean: {statistics.mean(values)}",
        f"Median: {statistics.median(values)}",
        f"Minimum: {min(values)}",
        f"Maximum: {max(values)}",
        f"Range: {max(values) - min(values)}",
        f"Population standard deviation: "
        f"{statistics.pstdev(values)}"
    ])


# ============================================================
# WEATHER
# ============================================================

WEATHER_CODES = {

    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",

    45: "Fog",
    48: "Depositing rime fog",

    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",

    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",

    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",

    66: "Light freezing rain",
    67: "Heavy freezing rain",

    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",

    77: "Snow grains",

    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",

    85: "Slight snow showers",
    86: "Heavy snow showers",

    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail"
}


def geocode_location(location):

    url = (
        "https://geocoding-api.open-meteo.com/v1/search"
    )

    response = requests.get(
        url,
        params={
            "name": location,
            "count": 1,
            "language": "en",
            "format": "json"
        },
        timeout=15
    )

    response.raise_for_status()

    data = response.json()

    results = data.get(
        "results",
        []
    )

    if not results:
        return None

    return results[0]


def get_weather(location):

    """
    Fetch current weather and 7-day forecast.

    Provider: Open-Meteo
    API key: Not required
    """

    try:

        place = geocode_location(
            location
        )

        if not place:

            return (
                f"Could not find the location: {location}"
            )

        latitude = place["latitude"]
        longitude = place["longitude"]

        city = place.get(
            "name",
            location
        )

        country = place.get(
            "country",
            ""
        )

        weather_url = (
            "https://api.open-meteo.com/v1/forecast"
        )

        response = requests.get(
            weather_url,
            params={

                "latitude": latitude,
                "longitude": longitude,

                "current": (
                    "temperature_2m,"
                    "relative_humidity_2m,"
                    "apparent_temperature,"
                    "is_day,"
                    "precipitation,"
                    "weather_code,"
                    "wind_speed_10m,"
                    "wind_direction_10m"
                ),

                "hourly": (
                    "temperature_2m,"
                    "precipitation_probability,"
                    "precipitation,"
                    "weather_code"
                ),

                "daily": (
                    "weather_code,"
                    "temperature_2m_max,"
                    "temperature_2m_min,"
                    "precipitation_probability_max,"
                    "sunrise,"
                    "sunset"
                ),

                "timezone": "auto",
                "forecast_days": 7
            },

            timeout=20
        )

        response.raise_for_status()

        data = response.json()

        current = data["current"]
        daily = data["daily"]
        hourly = data["hourly"]

        condition = WEATHER_CODES.get(
            current["weather_code"],
            "Unknown conditions"
        )

        output = [

            "WEATHER REPORT",
            "=" * 55,

            f"Location: {city}, {country}",

            f"Coordinates: {latitude}, {longitude}",

            f"Updated: {current['time']}",

            "",

            "CURRENT CONDITIONS",
            "-" * 40,

            f"Condition: {condition}",

            f"Temperature: "
            f"{current['temperature_2m']} °C",

            f"Feels like: "
            f"{current['apparent_temperature']} °C",

            f"Humidity: "
            f"{current['relative_humidity_2m']}%",

            f"Wind speed: "
            f"{current['wind_speed_10m']} km/h",

            f"Wind direction: "
            f"{current['wind_direction_10m']}°",

            f"Precipitation: "
            f"{current['precipitation']} mm",

            "",

            "TODAY'S HOURLY FORECAST",
            "-" * 40
        ]

        # Show the next available hourly entries.
        for i in range(
            min(12, len(hourly["time"]))
        ):

            hour_condition = WEATHER_CODES.get(
                hourly["weather_code"][i],
                "Unknown"
            )

            output.append(

                f"{hourly['time'][i]} | "

                f"{hour_condition} | "

                f"{hourly['temperature_2m'][i]} °C | "

                f"Rain probability: "
                f"{hourly['precipitation_probability'][i]}%"
            )

        output.extend([
            "",
            "7-DAY FORECAST",
            "-" * 40
        ])

        for i in range(
            len(daily["time"])
        ):

            forecast_condition = WEATHER_CODES.get(
                daily["weather_code"][i],
                "Unknown"
            )

            output.append(

                f"{daily['time'][i]}: "

                f"{forecast_condition}, "

                f"High "
                f"{daily['temperature_2m_max'][i]} °C, "

                f"Low "
                f"{daily['temperature_2m_min'][i]} °C, "

                f"Rain probability "
                f"{daily['precipitation_probability_max'][i]}%"
            )

        output.extend([
            "",
            f"Sunrise: {daily['sunrise'][0]}",
            f"Sunset: {daily['sunset'][0]}",
            "",
            "Source: Open-Meteo",
            "https://open-meteo.com/"
        ])

        return "\n".join(output)

    except requests.RequestException as error:

        return (
            f"Weather service error: {error}"
        )

    except (
        KeyError,
        IndexError,
        ValueError
    ) as error:

        return (
            f"Weather processing error: {error}"
        )


# ============================================================
# WEATHER QUERY ROUTING
# ============================================================

def extract_weather_location(query):

    query = query.strip()

    patterns = [

        r"\bweather\s+(?:in|at|for|near)\s+(.+)",

        r"\btemperature\s+(?:in|at|for|near)\s+(.+)",

        r"\bforecast\s+(?:in|at|for|near)\s+(.+)",

        r"\brain(?:fall)?\s+(?:in|at|for|near)\s+(.+)",

        r"\bweather\s+of\s+(.+)",

        r"\bforecast\s+of\s+(.+)"
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            query,
            re.IGNORECASE
        )

        if match:

            location = match.group(1)

            location = re.sub(
                r"[?.!,]+$",
                "",
                location
            ).strip()

            return location

    return None


# ============================================================
# CONVERSATION HISTORY
# ============================================================

def remember(user, assistant):

    HISTORY.append({

        "user": user,
        "assistant": assistant
    })


def get_context():

    if not HISTORY:

        return "No previous conversation."

    return "\n".join(

        f"User: {item['user']}\n"
        f"Needle: {item['assistant']}"

        for item in HISTORY
    )


# ============================================================
# QUERY ROUTER
# ============================================================

def handle_query(query):

    query = query.strip()

    if not query:
        return "Enter a query."

    lower = query.lower()

    # --------------------------------------------------------
    # COMMANDS
    # --------------------------------------------------------

    if lower in {
        "exit",
        "quit",
        "/exit"
    }:

        return "__EXIT__"

    if lower in {
        "/help",
        "help"
    }:

        return """
NEEDLE COMMANDS

Research:
    research <question>

Comparison:
    compare <subject A> vs <subject B>

Verification:
    verify <claim>
    fact check <claim>

Weather:
    weather in <city>
    forecast in <city>
    temperature in <city>

Calculator:
    calculate <expression>

Unit conversion:
    convert <value> <unit> to <unit>

Statistics:
    analyze <numbers>

General queries:
    Ask a research question directly.

Exit:
    exit
"""

    # --------------------------------------------------------
    # WEATHER
    # --------------------------------------------------------

    weather_keywords = re.search(

        r"\b("
        r"weather|"
        r"temperature|"
        r"forecast|"
        r"rainfall|"
        r"humidity|"
        r"wind speed|"
        r"thunderstorm"
        r")\b",

        lower
    )

    if weather_keywords:

        location = extract_weather_location(
            query
        )

        if not location:

            return (
                "Please specify a location. "
                "Example: weather in Kolkata"
            )

        return get_weather(
            location
        )

    # --------------------------------------------------------
    # CALCULATOR
    # --------------------------------------------------------

    if lower.startswith(
        ("calculate ", "calc ")
    ):

        expression = re.sub(
            r"^(calculate|calc)\s+",
            "",
            query,
            flags=re.IGNORECASE
        )

        return calculate(
            expression
        )

    # Direct arithmetic expression.
    if re.fullmatch(
        r"[\d\s+\-*/().%^×÷,]+",
        query
    ):

        return calculate(
            query
        )

    # --------------------------------------------------------
    # UNIT CONVERSION
    # --------------------------------------------------------

    if lower.startswith(
        ("convert ", "conversion ")
    ):

        return unit_conversion(
            query
        )

    # --------------------------------------------------------
    # STATISTICS
    # --------------------------------------------------------

    if lower.startswith(
        ("analyze ", "analyse ", "statistics ")
    ):

        return analyze_data(
            query
        )

    # --------------------------------------------------------
    # COMPARISON
    # --------------------------------------------------------

    if re.search(
        r"\b(vs\.?|versus|compared with|compared to)\b",
        lower
    ):

        return compare(
            query
        )

    # --------------------------------------------------------
    # VERIFICATION
    # --------------------------------------------------------

    if re.search(
        r"\b(verify|fact check|fact-check|check whether)\b",
        lower
    ):

        return verify_claim(
            query
        )

    # --------------------------------------------------------
    # GENERAL RESEARCH
    # --------------------------------------------------------

    if lower.startswith("research "):

        query = re.sub(
            r"^research\s+",
            "",
            query,
            flags=re.IGNORECASE
        )

    return research(
        query
    )


# ============================================================
# APPLICATION
# ============================================================

def main():

    print("=" * 60)

    print(
        f"{APP_NAME} RESEARCH ENGINE v{VERSION}"
    )

    print("=" * 60)

    print(
        "Research | Compare | Verify | Calculate | "
        "Convert | Analyse | Weather"
    )

    print(
        "Type /help for commands."
    )

    print(
        "Type exit to quit."
    )

    print("=" * 60)

    while True:

        try:

            query = input(
                "\nYou: "
            ).strip()

        except (
            KeyboardInterrupt,
            EOFError
        ):

            print(
                "\nNeedle terminated."
            )

            break

        if not query:
            continue

        try:

            answer = handle_query(
                query
            )

            if answer == "__EXIT__":

                print(
                    "Needle terminated."
                )

                break

            print(
                "\nNEEDLE:\n"
            )

            print(answer)

            remember(
                query,
                answer
            )

        except Exception as error:

            print(
                "\nNEEDLE ERROR:"
            )

            print(
                f"{type(error).__name__}: {error}"
            )


# ============================================================
# START
# ============================================================

if __name__ == "__main__":

    main()
