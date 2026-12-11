import json

from aarohi.config import initialize
from aarohi.engine import AarohiEngine

HELP = """Commands:
  /help                     Show this help
  /memories                 List saved memories
  /search <text>            Search memories
  /edit <id> <text>         Edit a memory
  /forget <id>              Delete a memory
  /export <path>            Export memory to JSON
  /import <path>            Import (merge) memory from JSON
  /instruct <text>          Add a global instruction
  /instructions             List global instructions
  /unstruct <number>        Remove an instruction by number
  /pref <domain> <key> <value>   Set a domain preference
  /autonomy <level>         assisted | guided | autonomous | advanced
  /model on|off             Enable/disable local model
  /tools                    List tools
  /tool <name> [json args]  Run a tool
  /quit                     Exit
Tip: say "remember that ..." to save a memory."""


def handle_command(aarohi, user_input):
    parts = user_input.split(maxsplit=2)
    cmd = parts[0].lower()
    arg1 = parts[1] if len(parts) > 1 else ""
    rest = user_input[len(parts[0]):].strip()

    if cmd == "/help":
        print(HELP)
    elif cmd == "/memories":
        items = aarohi.memory.list()
        if not items:
            print("Memory is empty.")
        for m in items:
            print(f"{m['id'][:8]}  [{m['category']}] {m['content']}")
    elif cmd == "/search":
        results = aarohi.memory.search(rest)
        if not results:
            print("No matches.")
        for m in results:
            print(f"{m['id'][:8]}  [{m['category']}] {m['content']}")
    elif cmd == "/edit":
        text = parts[2] if len(parts) > 2 else ""
        ok = aarohi.memory.edit(arg1, content=text) if text else False
        print("Updated." if ok else "Not found or no text given.")
    elif cmd == "/forget":
        print("Deleted." if aarohi.memory.delete(arg1) else "Not found.")
    elif cmd == "/export":
        print(f"Exported {aarohi.memory.export_to(rest)} memories.")
    elif cmd == "/import":
        print(f"Imported {aarohi.memory.import_from(rest)} memories.")
    elif cmd == "/instruct":
        aarohi.behaviour.add_instruction(rest)
        print("Instruction added.")
    elif cmd == "/instructions":
        items = aarohi.behaviour.preferences.get("global_instructions", [])
        if not items:
            print("None set.")
        for i, text in enumerate(items, 1):
            print(f"{i}. {text}")
    elif cmd == "/unstruct":
        ok = arg1.isdigit() and aarohi.behaviour.remove_instruction(int(arg1) - 1)
        print("Removed." if ok else "Invalid number.")
    elif cmd == "/pref":
        p = user_input.split(maxsplit=3)
        if len(p) < 4:
            print("Usage: /pref <domain> <key> <value>")
        else:
            aarohi.behaviour.set_domain_preference(p[1], p[2], p[3])
            print("Preference saved.")
    elif cmd == "/autonomy":
        aarohi.behaviour.set_autonomy(arg1)
        print(f"Autonomy set to {arg1}.")
    elif cmd == "/model":
        if arg1 in ("on", "off"):
            aarohi.model.set_enabled(arg1 == "on")
            print(f"Model {arg1}.")
        else:
            print("Usage: /model on|off")
    elif cmd == "/tools":
        for t in aarohi.tools.list_tools():
            print(f"{t['name']} ({t['risk']}): {t['description']}")
    elif cmd == "/tool":
        name = arg1
        args = json.loads(parts[2]) if len(parts) > 2 else {}
        print(aarohi.run_tool(name, args))
    else:
        print("Unknown command. Type /help.")


def main():
    initialize()
    aarohi = AarohiEngine()

    print("=" * 60)
    print("          AAROHI INTELLIGENCE ENGINE v1.0")
    print("=" * 60)
    print("Local memory: ACTIVE")
    print("Behaviour engine: ACTIVE")
    print("Intent routing: ACTIVE")
    print("Model adapter: CONFIGURABLE")
    print()
    print("Type /help for commands.")
    print()

    while True:
        try:
            user_input = input("You > ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nAarohi > Session ended.")
            break

        if not user_input:
            continue

        command = user_input.lower()
        if command in ["/quit", "/exit"]:
            print("Aarohi > Goodbye.")
            break

        try:
            if user_input.startswith("/"):
                handle_command(aarohi, user_input)
                continue

            result = aarohi.process(user_input)
            if isinstance(result, dict) and result.get("type") == "memory_confirmation":
                print(f"Aarohi > Save this to memory? \"{result['content']}\"")
                if input("Confirm (y/n) > ").strip().lower() in ("y", "yes"):
                    aarohi.confirm_memory(result)
                    print("Aarohi > Saved.")
                else:
                    print("Aarohi > Cancelled.")
            else:
                print(f"Aarohi > {result}")
        except Exception as error:
            print(f"[ERROR] {error}")


if __name__ == "__main__":
    main()
