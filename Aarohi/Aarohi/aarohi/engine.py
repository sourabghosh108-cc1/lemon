from .config import PERMISSIONS_FILE, load_json
from .memory import MemoryManager
from .behaviour import BehaviourEngine
from .router import classify
from .model import LocalModel
from .tools import ToolRegistry


class AarohiEngine:
    def __init__(self):
        self.memory = MemoryManager()
        self.behaviour = BehaviourEngine()
        self.model = LocalModel()
        self.tools = ToolRegistry()
        self.permissions = load_json(PERMISSIONS_FILE)

    def process(self, user_text):
        route = classify(user_text)
        action = route["action"]
        domain = route["domain"]

        # Memory saving requires confirmation.
        if action == "memory_save":
            content = user_text
            prefixes = [
                "remember that", "remember this",
                "save this", "save that", "keep in memory"
            ]
            for prefix in prefixes:
                index = content.lower().find(prefix)
                if index >= 0:
                    content = content[index + len(prefix):].strip(" :,.")
                    break
            if not content:
                return "What would you like me to remember?"
            return {
                "type": "memory_confirmation",
                "content": content,
                "category": domain
            }

        if action == "memory_show":
            memories = self.memory.list()
            if not memories:
                return "Your local memory is empty."
            return "\n".join(
                f"{m['id'][:8]}  [{m['category']}] {m['content']}"
                for m in memories
            )

        if action == "memory_delete_help":
            return (
                "To delete a memory, use /memories to find its ID, "
                "then /forget <id>."
            )

        return self.answer(user_text, domain)

    def confirm_memory(self, pending):
        return self.memory.add(pending["content"], pending["category"])

    def answer(self, user_text, domain):
        system = self.behaviour.build_prompt(domain)
        context = self.memory.get_context(user_text)
        if context:
            system += "\n\nRelevant user memory (context only):\n" + context
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user_text}
        ]
        if not self.model.config.get("enabled", False):
            return (
                f"[model disabled] Detected domain: {domain}. "
                "Enable the model with /model on "
                "(or set \"enabled\": true in config.json)."
            )
        try:
            return self.model.chat(messages)
        except RuntimeError as error:
            return f"[model error] {error}"

    def run_tool(self, name, args=None, confirmed=False):
        return self.tools.execute(
            name, args, self.permissions, confirmed
        )
