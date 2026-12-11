"""
NEEDLE DESKTOP EXTENSIONS
Translation + OpenStreetMap + Needle tool calling

Run:
    py needle_maps_translate.py

Install:
    py -m pip install cactus-needle requests argostranslate langdetect

Translation models are downloaded automatically when needed.
Maps use OpenStreetMap, Nominatim, Overpass and OSRM.
"""

import json
import re
import threading
import time
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox

import requests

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


# ============================================================
# CONFIGURATION
# ============================================================

APP_NAME = "NEEDLE DESKTOP"
USER_AGENT = "NeedleDesktop/1.0 (OpenStreetMap research project)"

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OSRM_URL = "https://router.project-osrm.org/route/v1/driving"

LANGUAGES = {
    "English": "en",
    "Hindi": "hi",
    "Bengali": "bn",
    "Spanish": "es",
    "French": "fr",
    "German": "de",
    "Italian": "it",
    "Portuguese": "pt",
    "Russian": "ru",
    "Arabic": "ar",
    "Chinese": "zh",
    "Japanese": "ja",
    "Korean": "ko",
    "Dutch": "nl",
    "Polish": "pl",
    "Turkish": "tr",
    "Tamil": "ta",
    "Telugu": "te",
    "Marathi": "mr",
    "Gujarati": "gu",
    "Urdu": "ur",
    "Punjabi": "pa",
}

NEARBY_CATEGORIES = {
    "hospital": ("amenity", "hospital"),
    "pharmacy": ("amenity", "pharmacy"),
    "restaurant": ("amenity", "restaurant"),
    "school": ("amenity", "school"),
    "atm": ("amenity", "atm"),
    "bank": ("amenity", "bank"),
    "cafe": ("amenity", "cafe"),
    "hotel": ("tourism", "hotel"),
    "police": ("amenity", "police"),
    "fuel": ("amenity", "fuel"),
    "bus station": ("amenity", "bus_station"),
    "park": ("leisure", "park"),
    "library": ("amenity", "library"),
    "university": ("amenity", "university"),
}


# ============================================================
# HTTP SESSION
# ============================================================

session = requests.Session()
session.headers.update({
    "User-Agent": USER_AGENT,
    "Accept": "application/json",
})

_last_nominatim_request = 0


def nominatim_request(params):
    global _last_nominatim_request

    elapsed = time.time() - _last_nominatim_request

    if elapsed < 1.1:
        time.sleep(1.1 - elapsed)

    response = session.get(
        NOMINATIM_URL,
        params=params,
        timeout=25
    )

    _last_nominatim_request = time.time()
    response.raise_for_status()

    return response.json()


# ============================================================
# TRANSLATION
# ============================================================

def detect_language(text):
    if not LANGDETECT_AVAILABLE:
        raise RuntimeError(
            "Install language detection first:\n"
            "py -m pip install langdetect"
        )

    try:
        return detect(text)
    except Exception:
        raise RuntimeError("Could not detect the input language.")


def get_argos_languages():
    if not ARGOS_AVAILABLE:
        raise RuntimeError(
            "Install Argos Translate:\n"
            "py -m pip install argostranslate"
        )

    return argostranslate.translate.get_installed_languages()


def install_translation_model(source_code, target_code):
    if not ARGOS_AVAILABLE:
        raise RuntimeError("Argos Translate is not installed.")

    available = argostranslate.package.get_available_packages()

    package = next(
        (
            item for item in available
            if item.from_code == source_code
            and item.to_code == target_code
        ),
        None
    )

    if package is None:
        raise RuntimeError(
            f"No direct Argos translation model is available "
            f"for {source_code} -> {target_code}."
        )

    package_path = package.download()

    argostranslate.package.install_from_path(package_path)


def translate_text(text, source_language, target_language):
    """
    Translate text locally using Argos Translate.

    source_language can be a language code or 'auto'.
    target_language must be a language code.
    """

    if not text.strip():
        raise ValueError("Enter text to translate.")

    if not ARGOS_AVAILABLE:
        raise RuntimeError(
            "Argos Translate is missing. Run:\n"
            "py -m pip install argostranslate"
        )

    if source_language == "auto":
        source_language = detect_language(text)

    if source_language == target_language:
        return {
            "source_language": source_language,
            "target_language": target_language,
            "translated_text": text,
        }

    languages = get_argos_languages()

    source = next(
        (lang for lang in languages if lang.code == source_language),
        None
    )

    target = next(
        (lang for lang in languages if lang.code == target_language),
        None
    )

    if source is None or target is None:
        install_translation_model(source_language, target_language)
        languages = get_argos_languages()

        source = next(
            (lang for lang in languages if lang.code == source_language),
            None
        )

        target = next(
            (lang for lang in languages if lang.code == target_language),
            None
        )

    if source is None or target is None:
        raise RuntimeError("Translation languages could not be loaded.")

    translation = source.get_translation(target)

    if translation is None:
        install_translation_model(source_language, target_language)

        languages = get_argos_languages()

        source = next(
            lang for lang in languages if lang.code == source_language
        )

        target = next(
            lang for lang in languages if lang.code == target_language
        )

        translation = source.get_translation(target)

    if translation is None:
        raise RuntimeError(
            f"No installed translation path for "
            f"{source_language} -> {target_language}."
        )

    result = translation.translate(text)

    return {
        "source_language": source_language,
        "target_language": target_language,
        "translated_text": result,
    }


# ============================================================
# MAPS: GEOCODING
# ============================================================

def geocode(place):
    """
    Find a place or address and return geographic coordinates.
    """

    if not place.strip():
        raise ValueError("Enter a place or address.")

    results = nominatim_request({
        "q": place,
        "format": "jsonv2",
        "limit": 1,
        "addressdetails": 1,
    })

    if not results:
        raise RuntimeError(f"Location not found: {place}")

    result = results[0]

    return {
        "name": result.get("display_name", place),
        "latitude": float(result["lat"]),
        "longitude": float(result["lon"]),
        "type": result.get("type", "unknown"),
    }


# ============================================================
# MAPS: PLACE SEARCH
# ============================================================

def search_places(query):
    """
    Search for places, addresses, landmarks and locations.
    """

    if not query.strip():
        raise ValueError("Enter a place to search.")

    results = nominatim_request({
        "q": query,
        "format": "jsonv2",
        "limit": 8,
        "addressdetails": 1,
    })

    places = []

    for result in results:
        places.append({
            "name": result.get("display_name", "Unknown"),
            "latitude": float(result["lat"]),
            "longitude": float(result["lon"]),
            "type": result.get("type", "unknown"),
            "category": result.get("category", "unknown"),
        })

    return {
        "query": query,
        "count": len(places),
        "places": places,
    }


# ============================================================
# MAPS: NEARBY SEARCH
# ============================================================

def find_nearby(category, location, radius_m=3000):
    """
    Find nearby services using OpenStreetMap Overpass data.
    """

    category = category.lower().strip()

    if category not in NEARBY_CATEGORIES:
        raise ValueError(
            "Unsupported category. Available categories: "
            + ", ".join(NEARBY_CATEGORIES.keys())
        )

    radius_m = max(100, min(int(radius_m), 20000))

    location_data = geocode(location)

    lat = location_data["latitude"]
    lon = location_data["longitude"]

    tag_key, tag_value = NEARBY_CATEGORIES[category]

    query = f"""
    [out:json][timeout:25];
    (
      node["{tag_key}"="{tag_value}"](around:{radius_m},{lat},{lon});
      way["{tag_key}"="{tag_value}"](around:{radius_m},{lat},{lon});
      relation["{tag_key}"="{tag_value}"](around:{radius_m},{lat},{lon});
    );
    out center;
    """

    response = session.post(
        OVERPASS_URL,
        data={"data": query},
        timeout=35
    )

    response.raise_for_status()

    elements = response.json().get("elements", [])

    places = []

    for element in elements:
        tags = element.get("tags", {})

        if "lat" in element:
            place_lat = element["lat"]
            place_lon = element["lon"]
        else:
            center = element.get("center", {})
            place_lat = center.get("lat")
            place_lon = center.get("lon")

        if place_lat is None or place_lon is None:
            continue

        places.append({
            "name": tags.get("name", "Unnamed place"),
            "latitude": place_lat,
            "longitude": place_lon,
            "address": tags.get("addr:full", ""),
            "category": category,
        })

    return {
        "category": category,
        "location": location_data["name"],
        "radius_m": radius_m,
        "count": len(places),
        "places": places,
    }


# ============================================================
# MAPS: DIRECTIONS
# ============================================================

def get_directions(origin, destination):
    """
    Calculate a driving route between two locations using OSRM.
    """

    start = geocode(origin)
    end = geocode(destination)

    coordinates = (
        f"{start['longitude']},{start['latitude']};"
        f"{end['longitude']},{end['latitude']}"
    )

    response = session.get(
        f"{OSRM_URL}/{coordinates}",
        params={
            "overview": "false",
            "steps": "false",
        },
        timeout=30
    )

    response.raise_for_status()

    data = response.json()

    if data.get("code") != "Ok" or not data.get("routes"):
        raise RuntimeError("No driving route was found.")

    route = data["routes"][0]

    distance_km = route["distance"] / 1000
    duration_minutes = route["duration"] / 60

    map_url = (
        "https://www.openstreetmap.org/directions"
        "?engine=fossgis_osrm_car"
        f"&route={start['latitude']},{start['longitude']}"
        f";{end['latitude']},{end['longitude']}"
    )

    return {
        "origin": start["name"],
        "destination": end["name"],
        "distance_km": round(distance_km, 2),
        "duration_minutes": round(duration_minutes, 1),
        "map_url": map_url,
    }


# ============================================================
# NEEDLE TOOL DEFINITIONS
# ============================================================

def translate_tool(text: str, target_language: str, source_language: str = "auto"):
    """
    Translate text into a requested language.
    Example: Translate hello into Hindi.
    """

    return translate_text(
        text,
        source_language.lower(),
        target_language.lower()
    )


def search_places_tool(query: str):
    """
    Search OpenStreetMap for a named place, address or landmark.
    """

    return search_places(query)


def nearby_tool(category: str, location: str, radius_m: int = 3000):
    """
    Find nearby hospitals, pharmacies, restaurants, schools,
    banks, ATMs, hotels, cafes, police stations and other services.
    """

    return find_nearby(category, location, radius_m)


def directions_tool(origin: str, destination: str):
    """
    Find driving directions between two places.
    """

    return get_directions(origin, destination)


# ============================================================
# INITIALISE NEEDLE
# ============================================================

agent = None
needle_error = None

if NEEDLE_AVAILABLE:
    try:
        tools = [
            needle.tool(
                triggers=[
                    r"\btranslate\b",
                    r"\btranslation\b",
                    r"\binto\s+(hindi|english|bengali|french|spanish)\b",
                ]
            )(translate_tool),

            needle.tool(
                triggers=[
                    r"\bsearch\s+(for\s+)?(a\s+)?(place|location|address)\b",
                    r"\bfind\s+(the\s+)?(location|address|place)\b",
                    r"\bwhere\s+is\b",
                ]
            )(search_places_tool),

            needle.tool(
                triggers=[
                    r"\bnearby\b",
                    r"\bnearest\b",
                    r"\bnear\s+me\b",
                    r"\bnear\s+\w+",
                ]
            )(nearby_tool),

            needle.tool(
                triggers=[
                    r"\bdirections?\b",
                    r"\broute\b",
                    r"\bhow\s+do\s+i\s+get\b",
                    r"\bfrom\s+.+\s+to\s+",
                ]
            )(directions_tool),
        ]

        agent = needle.Needle(tools=tools)

    except Exception as error:
        needle_error = str(error)


# ============================================================
# DESKTOP GUI
# ============================================================

class NeedleDesktop:

    def __init__(self, root):
        self.root = root

        self.root.title(APP_NAME)
        self.root.geometry("1050x760")
        self.root.minsize(850, 600)

        self.last_map_url = None

        self.setup_style()
        self.setup_interface()

    def setup_style(self):
        style = ttk.Style()

        try:
            style.theme_use("clam")
        except Exception:
            pass

        self.root.configure(bg="#10141c")

        style.configure(
            "TFrame",
            background="#10141c"
        )

        style.configure(
            "TLabel",
            background="#10141c",
            foreground="#e8edf5",
            font=("Segoe UI", 10)
        )

        style.configure(
            "Header.TLabel",
            font=("Segoe UI", 20, "bold"),
            foreground="#f4c542"
        )

        style.configure(
            "TButton",
            font=("Segoe UI", 10),
            padding=8
        )

        style.configure(
            "TNotebook",
            background="#10141c",
            borderwidth=0
        )

        style.configure(
            "TNotebook.Tab",
            padding=(16, 9),
            font=("Segoe UI", 10, "bold")
        )

    def setup_interface(self):

        header = ttk.Frame(self.root, padding=15)
        header.pack(fill="x")

        ttk.Label(
            header,
            text="NEEDLE",
            style="Header.TLabel"
        ).pack(side="left")

        ttk.Label(
            header,
            text="TRANSLATION  |  MAPS  |  TOOL TESTING"
        ).pack(side="right")

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=8)

        self.translation_tab = ttk.Frame(self.notebook, padding=15)
        self.maps_tab = ttk.Frame(self.notebook, padding=15)
        self.needle_tab = ttk.Frame(self.notebook, padding=15)

        self.notebook.add(
            self.translation_tab,
            text="Translation"
        )

        self.notebook.add(
            self.maps_tab,
            text="Maps"
        )

        self.notebook.add(
            self.needle_tab,
            text="Needle Console"
        )

        self.build_translation_tab()
        self.build_maps_tab()
        self.build_needle_tab()

        self.status = tk.StringVar(value="Ready")

        ttk.Label(
            self.root,
            textvariable=self.status,
            anchor="w",
            padding=8
        ).pack(fill="x")

    # --------------------------------------------------------
    # TRANSLATION TAB
    # --------------------------------------------------------

    def build_translation_tab(self):

        tab = self.translation_tab

        ttk.Label(
            tab,
            text="LOCAL TRANSLATION",
            style="Header.TLabel"
        ).pack(anchor="w", pady=(0, 15))

        language_frame = ttk.Frame(tab)
        language_frame.pack(fill="x", pady=8)

        ttk.Label(
            language_frame,
            text="Source language"
        ).pack(side="left")

        self.source_language = tk.StringVar(value="Auto detect")

        source_options = ["Auto detect"] + list(LANGUAGES.keys())

        ttk.Combobox(
            language_frame,
            textvariable=self.source_language,
            values=source_options,
            state="readonly",
            width=20
        ).pack(side="left", padx=10)

        ttk.Label(
            language_frame,
            text="Target language"
        ).pack(side="left", padx=(20, 0))

        self.target_language = tk.StringVar(value="English")

        ttk.Combobox(
            language_frame,
            textvariable=self.target_language,
            values=list(LANGUAGES.keys()),
            state="readonly",
            width=20
        ).pack(side="left", padx=10)

        ttk.Label(
            tab,
            text="INPUT TEXT"
        ).pack(anchor="w", pady=(15, 5))

        self.translation_input = tk.Text(
            tab,
            height=10,
            wrap="word",
            bg="#1a2230",
            fg="white",
            insertbackground="white",
            font=("Segoe UI", 11),
            relief="flat",
            padx=10,
            pady=10
        )

        self.translation_input.pack(fill="both", expand=True)

        ttk.Button(
            tab,
            text="Translate",
            command=self.start_translation
        ).pack(anchor="e", pady=12)

        ttk.Label(
            tab,
            text="TRANSLATED OUTPUT"
        ).pack(anchor="w", pady=(5, 5))

        self.translation_output = tk.Text(
            tab,
            height=9,
            wrap="word",
            bg="#1a2230",
            fg="#a9e6bd",
            insertbackground="white",
            font=("Segoe UI", 11),
            relief="flat",
            padx=10,
            pady=10
        )

        self.translation_output.pack(fill="both", expand=True)

    def start_translation(self):

        text = self.translation_input.get("1.0", "end").strip()

        if not text:
            messagebox.showwarning("Translation", "Enter text first.")
            return

        source_name = self.source_language.get()
        target_name = self.target_language.get()

        source_code = (
            "auto" if source_name == "Auto detect"
            else LANGUAGES[source_name]
        )

        target_code = LANGUAGES[target_name]

        self.run_background(
            lambda: translate_text(
                text,
                source_code,
                target_code
            ),
            self.show_translation
        )

    def show_translation(self, result):

        self.translation_output.delete("1.0", "end")

        self.translation_output.insert(
            "end",
            f"Detected/source language: {result['source_language']}\n"
            f"Target language: {result['target_language']}\n\n"
            f"{result['translated_text']}"
        )

    # --------------------------------------------------------
    # MAPS TAB
    # --------------------------------------------------------

    def build_maps_tab(self):

        tab = self.maps_tab

        ttk.Label(
            tab,
            text="OPENSTREETMAP EXPLORER",
            style="Header.TLabel"
        ).pack(anchor="w", pady=(0, 15))

        # Place search

        ttk.Label(
            tab,
            text="Search for a place or address"
        ).pack(anchor="w")

        search_frame = ttk.Frame(tab)
        search_frame.pack(fill="x", pady=5)

        self.place_query = tk.StringVar()

        ttk.Entry(
            search_frame,
            textvariable=self.place_query
        ).pack(side="left", fill="x", expand=True)

        ttk.Button(
            search_frame,
            text="Search",
            command=self.start_place_search
        ).pack(side="left", padx=5)

        # Nearby search

        ttk.Separator(tab).pack(fill="x", pady=15)

        ttk.Label(
            tab,
            text="Find nearby services"
        ).pack(anchor="w")

        nearby_frame = ttk.Frame(tab)
        nearby_frame.pack(fill="x", pady=5)

        self.nearby_category = tk.StringVar(value="hospital")
        self.nearby_location = tk.StringVar(value="Siliguri")
        self.nearby_radius = tk.StringVar(value="3000")

        ttk.Combobox(
            nearby_frame,
            textvariable=self.nearby_category,
            values=list(NEARBY_CATEGORIES.keys()),
            width=18,
            state="readonly"
        ).pack(side="left", padx=(0, 5))

        ttk.Entry(
            nearby_frame,
            textvariable=self.nearby_location,
            width=25
        ).pack(side="left", padx=5)

        ttk.Entry(
            nearby_frame,
            textvariable=self.nearby_radius,
            width=9
        ).pack(side="left", padx=5)

        ttk.Button(
            nearby_frame,
            text="Find Nearby",
            command=self.start_nearby_search
        ).pack(side="left", padx=5)

        # Directions

        ttk.Separator(tab).pack(fill="x", pady=15)

        ttk.Label(
            tab,
            text="Driving directions"
        ).pack(anchor="w")

        direction_frame = ttk.Frame(tab)
        direction_frame.pack(fill="x", pady=5)

        self.origin = tk.StringVar()
        self.destination = tk.StringVar()

        ttk.Entry(
            direction_frame,
            textvariable=self.origin
        ).pack(side="left", fill="x", expand=True, padx=(0, 5))

        ttk.Label(
            direction_frame,
            text="TO"
        ).pack(side="left", padx=5)

        ttk.Entry(
            direction_frame,
            textvariable=self.destination
        ).pack(side="left", fill="x", expand=True, padx=5)

        ttk.Button(
            direction_frame,
            text="Route",
            command=self.start_directions
        ).pack(side="left", padx=5)

        # Results

        ttk.Separator(tab).pack(fill="x", pady=15)

        ttk.Label(
            tab,
            text="MAP RESULTS"
        ).pack(anchor="w", pady=5)

        self.map_output = tk.Text(
            tab,
            height=15,
            wrap="word",
            bg="#1a2230",
            fg="white",
            insertbackground="white",
            font=("Consolas", 10),
            relief="flat",
            padx=10,
            pady=10
        )

        self.map_output.pack(fill="both", expand=True)

        buttons = ttk.Frame(tab)
        buttons.pack(fill="x", pady=8)

        ttk.Button(
            buttons,
            text="Open in OpenStreetMap",
            command=self.open_map
        ).pack(side="left")

        ttk.Button(
            buttons,
            text="Clear Results",
            command=lambda: self.map_output.delete("1.0", "end")
        ).pack(side="right")

    def start_place_search(self):

        query = self.place_query.get().strip()

        if not query:
            return

        self.run_background(
            lambda: search_places(query),
            self.show_place_results
        )

    def start_nearby_search(self):

        category = self.nearby_category.get()
        location = self.nearby_location.get().strip()

        try:
            radius = int(self.nearby_radius.get())
        except ValueError:
            messagebox.showerror("Maps", "Radius must be a number.")
            return

        if not location:
            messagebox.showwarning("Maps", "Enter a location.")
            return

        self.run_background(
            lambda: find_nearby(category, location, radius),
            self.show_nearby_results
        )

    def start_directions(self):

        origin = self.origin.get().strip()
        destination = self.destination.get().strip()

        if not origin or not destination:
            messagebox.showwarning(
                "Maps",
                "Enter both origin and destination."
            )
            return

        self.run_background(
            lambda: get_directions(origin, destination),
            self.show_direction_results
        )

    def show_place_results(self, result):

        self.map_output.delete("1.0", "end")

        self.map_output.insert(
            "end",
            f"SEARCH: {result['query']}\n"
            f"RESULTS: {result['count']}\n\n"
        )

        for index, place in enumerate(result["places"], 1):

            self.map_output.insert(
                "end",
                f"{index}. {place['name']}\n"
                f"   Type: {place['type']}\n"
                f"   Coordinates: {place['latitude']}, "
                f"{place['longitude']}\n\n"
            )

        if result["places"]:
            first = result["places"][0]

            self.last_map_url = (
                "https://www.openstreetmap.org/"
                f"?mlat={first['latitude']}"
                f"&mlon={first['longitude']}"
                "#map=16/"
                f"{first['latitude']}/{first['longitude']}"
            )

    def show_nearby_results(self, result):

        self.map_output.delete("1.0", "end")

        self.map_output.insert(
            "end",
            f"NEARBY SEARCH: {result['category']}\n"
            f"LOCATION: {result['location']}\n"
            f"RADIUS: {result['radius_m']} metres\n"
            f"RESULTS: {result['count']}\n\n"
        )

        for index, place in enumerate(result["places"], 1):

            self.map_output.insert(
                "end",
                f"{index}. {place['name']}\n"
                f"   {place['address']}\n"
                f"   Coordinates: {place['latitude']}, "
                f"{place['longitude']}\n\n"
            )

        if result["places"]:
            first = result["places"][0]

            self.last_map_url = (
                "https://www.openstreetmap.org/"
                f"?mlat={first['latitude']}"
                f"&mlon={first['longitude']}"
                "#map=16/"
                f"{first['latitude']}/{first['longitude']}"
            )

    def show_direction_results(self, result):

        self.map_output.delete("1.0", "end")

        self.map_output.insert(
            "end",
            "ROUTE FOUND\n\n"
            f"FROM: {result['origin']}\n"
            f"TO: {result['destination']}\n\n"
            f"DISTANCE: {result['distance_km']} km\n"
            f"ESTIMATED DRIVING TIME: "
            f"{result['duration_minutes']} minutes\n\n"
            "The route can be opened in OpenStreetMap."
        )

        self.last_map_url = result["map_url"]

    def open_map(self):

        if not self.last_map_url:
            messagebox.showinfo(
                "Maps",
                "Search for a place or calculate a route first."
            )
            return

        webbrowser.open(self.last_map_url)

    # --------------------------------------------------------
    # NEEDLE CONSOLE
    # --------------------------------------------------------

    def build_needle_tab(self):

        tab = self.needle_tab

        ttk.Label(
            tab,
            text="NEEDLE TOOL TESTING",
            style="Header.TLabel"
        ).pack(anchor="w", pady=(0, 12))

        if not NEEDLE_AVAILABLE:

            ttk.Label(
                tab,
                text="Needle is not installed.\n"
                "Run: py -m pip install cactus-needle"
            ).pack(anchor="w")

        elif needle_error:

            ttk.Label(
                tab,
                text=f"Needle initialization failed:\n{needle_error}"
            ).pack(anchor="w")

        else:

            ttk.Label(
                tab,
                text="Needle is connected to four tools:\n"
                "• Translation\n"
                "• Place search\n"
                "• Nearby services\n"
                "• Driving directions"
            ).pack(anchor="w", pady=8)

        ttk.Label(
            tab,
            text="ENTER A NATURAL LANGUAGE REQUEST"
        ).pack(anchor="w", pady=(15, 5))

        self.needle_input = tk.Text(
            tab,
            height=5,
            wrap="word",
            bg="#1a2230",
            fg="white",
            insertbackground="white",
            font=("Segoe UI", 11),
            relief="flat",
            padx=10,
            pady=10
        )

        self.needle_input.pack(fill="x")

        ttk.Button(
            tab,
            text="Run with Needle",
            command=self.start_needle
        ).pack(anchor="e", pady=10)

        ttk.Label(
            tab,
            text="NEEDLE OUTPUT"
        ).pack(anchor="w", pady=5)

        self.needle_output = tk.Text(
            tab,
            height=18,
            wrap="word",
            bg="#1a2230",
            fg="#a9e6bd",
            insertbackground="white",
            font=("Consolas", 10),
            relief="flat",
            padx=10,
            pady=10
        )

        self.needle_output.pack(fill="both", expand=True)

    def start_needle(self):

        if agent is None:
            messagebox.showerror(
                "Needle",
                needle_error or "Needle is unavailable."
            )
            return

        query = self.needle_input.get("1.0", "end").strip()

        if not query:
            return

        self.run_background(
            lambda: agent.run(query, max_steps=3),
            self.show_needle_results
        )

    def show_needle_results(self, result):

        self.needle_output.delete("1.0", "end")

        self.needle_output.insert(
            "end",
            json.dumps(
                result,
                indent=2,
                ensure_ascii=False,
                default=str
            )
        )

        # If a map tool returned a URL, allow opening it.
        results = result.get("results", [])

        for item in results:
            if isinstance(item, dict) and item.get("map_url"):
                self.last_map_url = item["map_url"]

    # --------------------------------------------------------
    # BACKGROUND EXECUTION
    # --------------------------------------------------------

    def run_background(self, function, callback):

        self.status.set("Working...")

        def worker():

            try:
                result = function()

                self.root.after(
                    0,
                    lambda: self.finish_success(callback, result)
                )

            except Exception as error:

                self.root.after(
                    0,
                    lambda: self.finish_error(str(error))
                )

        threading.Thread(
            target=worker,
            daemon=True
        ).start()

    def finish_success(self, callback, result):

        self.status.set("Ready")

        try:
            callback(result)
        except Exception as error:
            messagebox.showerror("Display error", str(error))

    def finish_error(self, error):

        self.status.set("Error")

        messagebox.showerror(
            "Operation failed",
            error
        )


# ============================================================
# START APPLICATION
# ============================================================

if __name__ == "__main__":

    root = tk.Tk()

    app = NeedleDesktop(root)

    root.mainloop()
