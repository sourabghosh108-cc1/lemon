import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CONFIG_FILE = BASE_DIR / "config.json"
MEMORY_FILE = DATA_DIR / "memory.json"
PREFERENCES_FILE = DATA_DIR / "preferences.json"
PERMISSIONS_FILE = DATA_DIR / "permissions.json"

DEFAULTS = {
    MEMORY_FILE: {"memories": []},
    PREFERENCES_FILE: {
        "global_instructions": [],
        "communication": {
            "tone": "friendly",
            "length": "concise",
            "language": "English"
        },
        "domains": {
            "mathematics": {},
            "astrology": {},
            "health": {},
            "coding": {},
            "research": {}
        },
        "autonomy_level": "guided"
    },
    PERMISSIONS_FILE: {
        "allow_read_only_tools": True,
        "allow_local_memory_write": True,
        "require_confirmation_for": [
            "external_action",
            "sensitive",
            "medical_action",
            "device_control"
        ]
    },
    CONFIG_FILE: {
        "model": {
            "provider": "llama_cpp_server",
            "base_url": "http://127.0.0.1:8080",
            "endpoint": "/v1/chat/completions",
            "model_name": "Lemon 1B",
            "enabled": False,
            "timeout": 90
        }
    }
}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(data, indent=4, ensure_ascii=False),
        encoding="utf-8"
    )
    temporary.replace(path)


def load_json(path):
    default = DEFAULTS[path]
    if not path.exists():
        write_json(path, default)
        return json.loads(json.dumps(default))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON root must be an object.")
        return data
    except Exception as error:
        backup = path.with_suffix(".invalid.json")
        try:
            path.replace(backup)
        except OSError:
            pass
        write_json(path, default)
        print(f"[WARNING] Invalid {path.name}: {error}")
        print("[WARNING] Defaults restored.")
        return json.loads(json.dumps(default))


def initialize():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for path, default in DEFAULTS.items():
        if not path.exists():
            write_json(path, default)
