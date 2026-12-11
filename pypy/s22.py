
# cli_maps_translate.py
# Terminal-only Translation + Maps + Needle Assistant
#
# Install:
# py -m pip install cactus-needle requests argostranslate langdetect
#
# Run:
# py cli_maps_translate.py

import json
import sys
import time
import requests

# ---------------------------------------------------------
# OPTIONAL COMPONENTS
# ---------------------------------------------------------

try:
    import needle
    NEEDLE_AVAILABLE = True
except ImportError:
    NEEDLE_AVAILABLE = False

try:
    import argostranslate.package
    import argostranslate.translate
    ARGOS_AVAILABLE = True
except ImportError:
    ARGOS_AVAILABLE = False

try:
    from langdetect import detect
    LANGDETECT_AVAILABLE = True
except ImportError:
    LANGDETECT_AVAILABLE = False


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

USER_AGENT = "CLI-Maps-Translate/1.0 (personal research project)"

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

# Multiple Overpass servers for automatic fallback
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter"
]

OSRM_URL = "https://router.project-osrm.org/route/v1/driving"

session = requests.Session()
session.headers.update({"User-Agent": USER_AGENT})

last_geocoding_request = 0


# ---------------------------------------------------------
# GENERAL UTILITIES
# ---------------------------------------------------------

def print_line():
    print("-" * 65)


def print_heading(text):
    print()
    print_line()
    print(text.upper())
    print_line()


def ask_input(prompt):
    try:
        return input(prompt).strip()
    except (KeyboardInterrupt, EOFError):
        print("\nExiting...")
        sys.exit(0)


def safe_request(method, url, **kwargs):
    try:
        response = session.request(
            method,
            url,
            timeout=30,
            **kwargs
        )
        response.raise_for_status()
        return response

    except requests.RequestException as exc:
        raise RuntimeError(
            f"Network request failed: {exc}"
        ) from exc


# ---------------------------------------------------------
# LANGUAGE DETECTION
# ---------------------------------------------------------

def detect_language(text):
    if not LANGDETECT_AVAILABLE:
        raise RuntimeError(
            "Language detection unavailable. "
            "Install langdetect."
        )

    try:
        return detect(text)

    except Exception as exc:
        raise RuntimeError(
            "Could not detect language. "
            "Specify the source language manually."
        ) from exc


# ---------------------------------------------------------
# TRANSLATION
# ---------------------------------------------------------

def get_translation_pair(source_code, target_code):

    if not ARGOS_AVAILABLE:
        raise RuntimeError(
            "Argos Translate is unavailable. "
            "Install argostranslate."
        )

    installed_languages = (
        argostranslate.translate.get_installed_languages()
    )

    source_language = next(
        (
            language for language in installed_languages
            if language.code == source_code
        ),
        None
    )

    target_language = next(
        (
            language for language in installed_languages
            if language.code == target_code
        ),
        None
    )

    if source_language and target_language:
        translation = source_language.get_translation(
            target_language
        )

        if translation:
            return translation

    print(
        f"\nDownloading translation package: "
        f"{source_code} -> {target_code}"
    )

    try:
        argostranslate.package.update_package_index()

        available_packages = (
            argostranslate.package.get_available_packages()
        )

        matching_package = next(
            (
                package for package in available_packages
                if package.from_code == source_code
                and package.to_code == target_code
            ),
            None
        )

        if matching_package is None:
            raise RuntimeError(
                f"No direct translation package found for "
                f"{source_code} -> {target_code}."
            )

        package_path = matching_package.download()

        argostranslate.package.install_from_path(
            package_path
        )

        installed_languages = (
            argostranslate.translate.get_installed_languages()
        )

        source_language = next(
            language for language in installed_languages
            if language.code == source_code
        )

        target_language = next(
            language for language in installed_languages
            if language.code == target_code
        )

        translation = source_language.get_translation(
            target_language
        )

        if not translation:
            raise RuntimeError(
                "Translation package installation failed."
            )

        return translation

    except Exception as exc:
        raise RuntimeError(
            f"Translation setup failed: {exc}"
        ) from exc


def translate_text(
    text,
    source_lang="auto",
    target_lang="en"
):

    text = text.strip()

    if not text:
        raise ValueError("Text cannot be empty.")

    if source_lang == "auto":
        source_lang = detect_language(text)

    if source_lang == target_lang:
        return {
            "source_language": source_lang,
            "target_language": target_lang,
            "translated_text": text
        }

    translator = get_translation_pair(
        source_lang,
        target_lang
    )

    translated = translator.translate(text)

    return {
        "source_language": source_lang,
        "target_language": target_lang,
        "translated_text": translated
    }


def translation_command():

    print_heading("Translation")

    if not ARGOS_AVAILABLE:
        print("Argos Translate is not installed.")
        return

    if not LANGDETECT_AVAILABLE:
        print("Language detection is not installed.")
        return

    print(
        "Language codes: en, hi, bn, fr, de, es, etc."
    )

    target = ask_input("Target language: ")

    if not target:
        print("Target language is required.")
        return

    source = ask_input(
        "Source language (or auto): "
    ) or "auto"

    text = ask_input("\nText to translate: ")

    try:
        result = translate_text(
            text,
            source,
            target
        )

        print_heading("Translation Result")

        print(
            "Source language:",
            result["source_language"]
        )

        print(
            "Target language:",
            result["target_language"]
        )

        print()
        print(result["translated_text"])

    except Exception as exc:
        print("\nTranslation error:", exc)


# ---------------------------------------------------------
# GEOCODING
# ---------------------------------------------------------

def geocode_location(location):

    global last_geocoding_request

    wait_time = 1.1 - (
        time.time() - last_geocoding_request
    )

    if wait_time > 0:
        time.sleep(wait_time)

    response = safe_request(
        "GET",
        NOMINATIM_URL,
        params={
            "q": location,
            "format": "jsonv2",
            "limit": 1
        }
    )

    last_geocoding_request = time.time()

    results = response.json()

    if not results:
        raise RuntimeError(
            f"Location not found: {location}"
        )

    result = results[0]

    return {
        "name": result.get(
            "display_name",
            location
        ),
        "latitude": float(result["lat"]),
        "longitude": float(result["lon"])
    }


# ---------------------------------------------------------
# PLACE SEARCH
# ---------------------------------------------------------

def search_places(query, limit=5):

    global last_geocoding_request

    wait_time = 1.1 - (
        time.time() - last_geocoding_request
    )

    if wait_time > 0:
        time.sleep(wait_time)

    response = safe_request(
        "GET",
        NOMINATIM_URL,
        params={
            "q": query,
            "format": "jsonv2",
            "limit": limit,
            "addressdetails": 1
        }
    )

    last_geocoding_request = time.time()

    results = response.json()

    places = []

    for item in results:

        places.append({
            "name": (
                item.get("name")
                or item.get("display_name")
            ),
            "address": item.get("display_name"),
            "latitude": float(item["lat"]),
            "longitude": float(item["lon"]),
            "type": item.get("type"),
            "category": item.get("category")
        })

    return places


def places_command():

    print_heading("Place Search")

    query = ask_input("Search for a place: ")

    if not query:
        return

    try:
        print("\nSearching OpenStreetMap...")

        places = search_places(query)

        if not places:
            print("No places found.")
            return

        for index, place in enumerate(places, 1):

            print()
            print(f"[{index}] {place['name']}")

            print("Address:", place["address"])

            print(
                "Coordinates:",
                place["latitude"],
                place["longitude"]
            )

            print("Type:", place["type"])

    except Exception as exc:
        print("Place search error:", exc)


# ---------------------------------------------------------
# NEARBY PLACES
# ---------------------------------------------------------

NEARBY_CATEGORIES = {

    "restaurant": ("amenity", "restaurant"),
    "cafe": ("amenity", "cafe"),
    "hospital": ("amenity", "hospital"),
    "pharmacy": ("amenity", "pharmacy"),
    "school": ("amenity", "school"),
    "college": ("amenity", "college"),
    "university": ("amenity", "university"),
    "bank": ("amenity", "bank"),
    "atm": ("amenity", "atm"),
    "hotel": ("tourism", "hotel"),
    "fuel": ("amenity", "fuel"),
    "park": ("leisure", "park"),
    "library": ("amenity", "library"),
    "bus_station": ("amenity", "bus_station"),
    "railway_station": ("railway", "station")

}


def nearby_places(
    category,
    location,
    radius=1500,
    limit=10
):

    if category not in NEARBY_CATEGORIES:

        available = ", ".join(
            NEARBY_CATEGORIES.keys()
        )

        raise ValueError(
            f"Unsupported category. "
            f"Available categories: {available}"
        )

    coordinates = geocode_location(location)

    latitude = coordinates["latitude"]
    longitude = coordinates["longitude"]

    tag, value = NEARBY_CATEGORIES[category]

    query = f"""
    [out:json][timeout:25];
    (
      node["{tag}"="{value}"](around:{radius},{latitude},{longitude});
      way["{tag}"="{value}"](around:{radius},{latitude},{longitude});
      relation["{tag}"="{value}"](around:{radius},{latitude},{longitude});
    );
    out center tags {limit};
    """

    # ---------------------------------------------
    # OVERPASS MULTI-SERVER FALLBACK
    # ---------------------------------------------

    data = None
    errors = []

    for server in OVERPASS_URLS:

        try:

            print(
                f"Trying map server: {server}"
            )

            response = safe_request(
                "POST",
                server,
                data={"data": query}
            )

            data = response.json()

            if "elements" not in data:
                raise RuntimeError(
                    "Invalid Overpass response."
                )

            print("Map server responded successfully.")
            break

        except Exception as exc:

            errors.append(
                f"{server}: {exc}"
            )

            print(
                "Server failed. Trying another..."
            )

            continue

    if data is None:

        raise RuntimeError(
            "All Overpass servers failed:\n"
            + "\n".join(errors)
        )

    # ---------------------------------------------
    # PROCESS RESULTS
    # ---------------------------------------------

    results = []

    for element in data.get("elements", []):

        tags = element.get("tags", {})

        name = tags.get(
            "name",
            "Unnamed place"
        )

        lat = element.get("lat")
        lon = element.get("lon")

        if lat is None or lon is None:

            center = element.get("center", {})

            lat = center.get("lat")
            lon = center.get("lon")

        if lat is None or lon is None:
            continue

        results.append({

            "name": name,

            "latitude": lat,

            "longitude": lon,

            "category": category,

            "address": tags.get(
                "addr:full",
                ""
            ),

            "website": tags.get(
                "website",
                ""
            ),

            "phone": tags.get(
                "phone",
                ""
            )

        })

        if len(results) >= limit:
            break

    return {
        "search_location": coordinates,
        "results": results
    }


def nearby_command():

    print_heading("Nearby Search")

    print("Categories:")

    print(
        ", ".join(
            NEARBY_CATEGORIES.keys()
        )
    )

    category = ask_input(
        "\nCategory: "
    ).lower()

    location = ask_input(
        "Location: "
    )

    radius_text = ask_input(
        "Search radius in metres (default 1500): "
    )

    try:

        radius = (
            int(radius_text)
            if radius_text
            else 1500
        )

        if radius < 1:
            raise ValueError(
                "Radius must be greater than zero."
            )

        print(
            "\nSearching nearby places..."
        )

        data = nearby_places(
            category,
            location,
            radius
        )

        results = data["results"]

        if not results:
            print("No nearby places found.")
            return

        print(
            f"\nFound {len(results)} places."
        )

        for index, place in enumerate(results, 1):

            print()
            print(f"[{index}] {place['name']}")

            print(
                "Coordinates:",
                place["latitude"],
                place["longitude"]
            )

            if place["address"]:
                print("Address:", place["address"])

            if place["phone"]:
                print("Phone:", place["phone"])

            if place["website"]:
                print("Website:", place["website"])

    except Exception as exc:

        print(
            "Nearby search error:",
            exc
        )


# ---------------------------------------------------------
# ROUTING / DIRECTIONS
# ---------------------------------------------------------

def get_directions(origin, destination):

    start = geocode_location(origin)
    end = geocode_location(destination)

    coordinates = (
        f"{start['longitude']},{start['latitude']};"
        f"{end['longitude']},{end['latitude']}"
    )

    url = f"{OSRM_URL}/{coordinates}"

    response = safe_request(
        "GET",
        url,
        params={
            "overview": "false",
            "steps": "true"
        }
    )

    data = response.json()

    if (
        data.get("code") != "Ok"
        or not data.get("routes")
    ):
        raise RuntimeError(
            "Could not calculate a route."
        )

    route = data["routes"][0]

    distance_km = (
        route["distance"] / 1000
    )

    duration_minutes = (
        route["duration"] / 60
    )

    steps = []

    for leg in route["legs"]:

        for step in leg.get("steps", []):

            name = (
                step.get("name")
                or "Unnamed road"
            )

            maneuver = step.get(
                "maneuver",
                {}
            )

            instruction = maneuver.get(
                "type",
                "Continue"
            )

            modifier = maneuver.get(
                "modifier"
            )

            if modifier:
                instruction += f" {modifier}"

            steps.append({

                "instruction": instruction,

                "road": name,

                "distance_metres": step.get(
                    "distance",
                    0
                )

            })

    return {

        "origin": start,

        "destination": end,

        "distance_km": round(
            distance_km,
            2
        ),

        "duration_minutes": round(
            duration_minutes,
            1
        ),

        "steps": steps

    }


def directions_command():

    print_heading("Directions")

    origin = ask_input(
        "Starting location: "
    )

    destination = ask_input(
        "Destination: "
    )

    if not origin or not destination:
        return

    try:

        print(
            "\nCalculating driving route..."
        )

        route = get_directions(
            origin,
            destination
        )

        print_heading("Route Result")

        print(
            "From:",
            route["origin"]["name"]
        )

        print(
            "To:",
            route["destination"]["name"]
        )

        print(
            "Distance:",
            route["distance_km"],
            "km"
        )

        print(
            "Estimated driving time:",
            route["duration_minutes"],
            "minutes"
        )

        print("\nRoute instructions:")

        for index, step in enumerate(
            route["steps"],
            1
        ):

            distance = round(
                step["distance_metres"]
            )

            print(
                f"{index}. "
                f"{step['instruction']} "
                f"onto {step['road']} "
                f"({distance} m)"
            )

    except Exception as exc:

        print(
            "Directions error:",
            exc
        )


# ---------------------------------------------------------
# NEEDLE TOOLS
# ---------------------------------------------------------

needle_agent = None


def initialize_needle():

    global needle_agent

    if not NEEDLE_AVAILABLE:
        return False

    try:

        @needle.tool(
            triggers=[
                r"translate",
                r"translation",
                r"convert .* language"
            ]
        )
        def translation_tool(
            text: str,
            target_language: str,
            source_language: str = "auto"
        ):

            """Translate text from a source language into a target language."""

            return translate_text(
                text,
                source_language,
                target_language
            )

        @needle.tool(
            triggers=[
                r"find .* place",
                r"search .* place",
                r"where is",
                r"locate"
            ]
        )
        def place_search_tool(
            query: str
        ):

            """Search for a named place or location."""

            return search_places(query)

        @needle.tool(
            triggers=[
                r"nearby",
                r"near me",
                r"near .*",
                r"find .* nearby"
            ]
        )
        def nearby_search_tool(
            category: str,
            location: str,
            radius: int = 1500
        ):

            """Find nearby places of a supported category."""

            return nearby_places(
                category.lower(),
                location,
                radius
            )

        @needle.tool(
            triggers=[
                r"directions",
                r"route",
                r"how do i get",
                r"navigate"
            ]
        )
        def directions_tool(
            origin: str,
            destination: str
        ):

            """Calculate a driving route between two locations."""

            return get_directions(
                origin,
                destination
            )

        tools = [
            translation_tool,
            place_search_tool,
            nearby_search_tool,
            directions_tool
        ]

        needle_agent = needle.Needle(
            tools=tools
        )

        return True

    except Exception as exc:

        print(
            "Needle initialization failed:",
            exc
        )

        needle_agent = None

        return False


def needle_command():

    print_heading("Needle Assistant")

    if not NEEDLE_AVAILABLE:
        print("Cactus Needle is not installed.")
        return

    if needle_agent is None:
        print("Needle could not be initialized.")
        return

    query = ask_input("Ask: ")

    if not query:
        return

    try:

        print(
            "\nNeedle is processing your request...\n"
        )

        result = needle_agent.run(
            query,
            max_steps=5,
            max_new_tokens=512,
            strict=True
        )

        print_heading("Needle Result")

        if isinstance(result, dict):

            print(
                json.dumps(
                    result,
                    indent=2,
                    ensure_ascii=False,
                    default=str
                )
            )

        else:
            print(result)

    except Exception as exc:

        print(
            "Needle error:",
            exc
        )


# ---------------------------------------------------------
# HELP
# ---------------------------------------------------------

def show_help():

    print_heading("Available Commands")

    print("""
translate
    Translate text using Argos Translate.

places
    Search for a named place using OpenStreetMap.

nearby
    Find nearby hospitals, cafes, restaurants, banks, etc.

directions
    Calculate a driving route between two locations.

ask
    Give Needle a natural-language request.
    Needle selects the relevant tool and extracts arguments.

help
    Show available commands.

exit
    Close the application.
""")

    print(
        "Supported nearby categories:"
    )

    print(
        ", ".join(
            NEARBY_CATEGORIES.keys()
        )
    )


# ---------------------------------------------------------
# MAIN CLI
# ---------------------------------------------------------

def main():

    print()
    print("=" * 65)
    print(
        "             CLI MAPS + TRANSLATION ENGINE"
    )
    print("=" * 65)

    print("\nComponents:")

    print(
        "Argos Translate:",
        "Available"
        if ARGOS_AVAILABLE
        else "Not installed"
    )

    print(
        "Language Detection:",
        "Available"
        if LANGDETECT_AVAILABLE
        else "Not installed"
    )

    print(
        "Cactus Needle:",
        "Available"
        if NEEDLE_AVAILABLE
        else "Not installed"
    )

    print(
        "Maps: OpenStreetMap + Nominatim + "
        "Overpass + OSRM"
    )

    if NEEDLE_AVAILABLE:

        print(
            "\nInitializing Needle..."
        )

        if initialize_needle():

            print(
                "Needle initialized successfully."
            )

        else:

            print(
                "Needle initialization failed. "
                "Direct commands remain available."
            )

    show_help()

    while True:

        try:

            print()

            command = ask_input(
                "CLI > "
            ).strip()

            if not command:
                continue

            command_lower = command.lower()

            if command_lower in (
                "exit",
                "quit",
                "/exit"
            ):

                print("Goodbye.")
                break

            elif command_lower in (
                "help",
                "/help"
            ):

                show_help()

            elif command_lower in (
                "translate",
                "/translate"
            ):

                translation_command()

            elif command_lower in (
                "places",
                "search",
                "/places"
            ):

                places_command()

            elif command_lower in (
                "nearby",
                "/nearby"
            ):

                nearby_command()

            elif command_lower in (
                "directions",
                "route",
                "/directions"
            ):

                directions_command()

            elif command_lower in (
                "ask",
                "/ask"
            ):

                needle_command()

            else:

                print(
                    "Unknown command. "
                    "Type 'help' to see available commands."
                )

        except KeyboardInterrupt:

            print(
                "\nUse 'exit' to close the application."
            )

        except Exception as exc:

            print(
                "Error:",
                exc
            )


if __name__ == "__main__":
    main()
