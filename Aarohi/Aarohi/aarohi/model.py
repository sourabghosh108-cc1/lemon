import json
import urllib.error
import urllib.request

from .config import CONFIG_FILE, load_json, write_json


class LocalModel:
    def __init__(self):
        self.reload()

    def reload(self):
        self.full_config = load_json(CONFIG_FILE)
        self.config = self.full_config.setdefault("model", {})

    def set_enabled(self, value):
        self.config["enabled"] = bool(value)
        write_json(CONFIG_FILE, self.full_config)

    def chat(self, messages, temperature=0.7, max_tokens=700):
        if not self.config.get("enabled", False):
            raise RuntimeError("Local model connection is disabled.")
        url = (
            self.config["base_url"].rstrip("/")
            + self.config["endpoint"]
        )
        payload = {
            "model": self.config.get("model_name", "Lemon 1B"),
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=int(self.config.get("timeout", 90))
            ) as response:
                result = json.loads(response.read().decode("utf-8"))
            return result["choices"][0]["message"]["content"]
        except urllib.error.URLError as error:
            raise RuntimeError(f"Cannot connect to local model: {error}")
