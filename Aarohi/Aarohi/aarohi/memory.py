import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .config import MEMORY_FILE, load_json, write_json


def _now():
    return datetime.now().isoformat(timespec="seconds")


class MemoryManager:
    def __init__(self):
        self.data = load_json(MEMORY_FILE)
        if not isinstance(self.data.get("memories"), list):
            self.data["memories"] = []

    def save(self):
        write_json(MEMORY_FILE, self.data)

    def add(self, content, category="general", tags=None):
        content = str(content).strip()
        if not content:
            raise ValueError("Memory content cannot be empty.")
        item = {
            "id": str(uuid4()),
            "content": content[:10000],
            "category": str(category or "general")[:100],
            "tags": [str(t)[:100] for t in (tags or [])][:30],
            "created_at": _now(),
            "updated_at": _now()
        }
        self.data["memories"].append(item)
        self.save()
        return item

    def list(self):
        return list(self.data["memories"])

    def get(self, memory_id):
        for item in self.data["memories"]:
            if item["id"] == memory_id or item["id"].startswith(memory_id):
                return item
        return None

    def search(self, query, limit=8):
        words = [w for w in str(query).lower().split() if len(w) > 2]
        scored = []
        for item in self.data["memories"]:
            haystack = " ".join([
                item["content"], item["category"], " ".join(item["tags"])
            ]).lower()
            score = sum(1 for w in words if w in haystack)
            if score:
                scored.append((score, item["updated_at"], item))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [entry[2] for entry in scored[:limit]]

    def edit(self, memory_id, content=None, category=None, tags=None):
        item = self.get(memory_id)
        if not item:
            return False
        if content is not None:
            item["content"] = str(content)[:10000]
        if category is not None:
            item["category"] = str(category)[:100]
        if tags is not None:
            item["tags"] = [str(t)[:100] for t in tags][:30]
        item["updated_at"] = _now()
        self.save()
        return True

    def delete(self, memory_id):
        item = self.get(memory_id)
        if not item:
            return False
        self.data["memories"].remove(item)
        self.save()
        return True

    def export_to(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.data, indent=4, ensure_ascii=False),
            encoding="utf-8"
        )
        return len(self.data["memories"])

    def import_from(self, path, merge=True):
        incoming = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(incoming, dict):
            raise ValueError("Import root must be an object.")
        if not isinstance(incoming.get("memories"), list):
            raise ValueError("Missing memories list.")
        imported = []
        for item in incoming["memories"]:
            if not isinstance(item, dict):
                continue
            if not isinstance(item.get("content"), str):
                continue
            imported.append({
                "id": str(item.get("id") or uuid4()),
                "content": item["content"][:10000],
                "category": str(
                    item.get("category", "general")
                )[:100],
                "tags": [
                    str(tag)[:100]
                    for tag in item.get("tags", [])
                    if isinstance(tag, str)
                ][:30],
                "created_at": item.get("created_at", ""),
                "updated_at": item.get("updated_at", "")
            })
        if not merge:
            self.data["memories"] = imported
        else:
            existing_ids = {
                item["id"] for item in self.data["memories"]
            }
            self.data["memories"].extend(
                item for item in imported
                if item["id"] not in existing_ids
            )
        self.save()
        return len(imported)

    def get_context(self, query, limit=8):
        results = self.search(query, limit)
        return "\n".join(
            f"- [{item['category']}] {item['content']}"
            for item in results
        )
