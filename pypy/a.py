
import ast
import json
import operator
import re
from collections import deque

import needle
from ddgs import DDGS


# ======================================================
# CONFIGURATION
# ======================================================

MODE = "CASUAL"
HISTORY = deque(maxlen=20)


# ======================================================
# MEMORY
# ======================================================

def remember(user, assistant):
    HISTORY.append({
        "user": user,
        "assistant": assistant
    })


def context():
    return "\n".join(
        f"User: {x['user']}\nAssistant: {x['assistant']}"
        for x in HISTORY
    ) or "No previous conversation."


# ======================================================
# MODE MANAGEMENT
# ======================================================

def switch_mode(message):
    global MODE

    command = message.lower().strip()

    if command in ("/casual", "switch to casual"):
        MODE = "CASUAL"
        return "Casual mode activated."

    if command in ("/serious", "switch to serious"):
        MODE = "SERIOUS"
        return "Serious mode activated."

    return None


# ======================================================
# CASUAL MODE
# ======================================================

def casual(message):
    text = message.lower().strip()

    if re.search(r"\b(hi|hello|hey|heyy)\b", text):
        return "Hey! What's going on?"

    if re.search(
        r"\b(how are you|how r u|how ru|how r u doing|"
        r"how are you doing|how you doing)\b",
        text
    ):
        return "I'm here and ready to chat! How are you?"

    if re.search(r"\b(thanks|thank you|thx)\b", text):
        return "You're welcome!"

    if re.search(r"\b(bye|goodbye|see you)\b", text):
        return "See you! Take care."

    if re.search(
        r"\b(sad|lonely|upset|feeling low|not feeling well)\b",
        text
    ):
        return "I'm sorry you're feeling that way. Want to talk about it?"

    if re.search(r"\b(sky is blue|beautiful day|nice weather)\b", text):
        return "Sounds lovely! Are you enjoying the day?"

    if re.search(r"\b(weather|temperature|forecast|rain)\b", text):
        return "Which city should I check the weather for?"

    return None


# ======================================================
# WEB SEARCH
# ======================================================

def search_web(query, limit=5):
    try:
        with DDGS() as ddgs:
            return list(ddgs.text(query, max_results=limit))
    except Exception as error:
        return [{"title": "Search error", "body": str(error), "href": ""}]


def format_results(results):
    if not results:
        return "No search results found."

    return "\n\n".join(
        f"{x.get('title', '')}\n"
        f"{x.get('body', '')}\n"
        f"Source: {x.get('href', '')}"
        for x in results
    )


# ======================================================
# CALCULATOR
# ======================================================

OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos
}


def calculate_expression(expression):

    def evaluate(node):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)):
                return node.value

        if isinstance(node, ast.BinOp):
            fn = OPS.get(type(node.op))
            if fn is None:
                raise ValueError("Unsupported operator")

            if isinstance(node.op, ast.Pow):
                exponent = evaluate(node.right)
                if abs(exponent) > 10:
                    raise ValueError("Exponent too large")
                return evaluate(node.left) ** exponent

            return fn(evaluate(node.left), evaluate(node.right))

        if isinstance(node, ast.UnaryOp):
            fn = OPS.get(type(node.op))
            if fn is None:
                raise ValueError("Unsupported operator")
            return fn(evaluate(node.operand))

        raise ValueError("Invalid expression")

    return evaluate(ast.parse(expression, mode="eval").body)


# ======================================================
# TOOL DEFINITIONS
# No decorators required
# ======================================================

TOOLS = [
    {
        "name": "research",
        "description": "Search for factual information about a topic.",
        "triggers": [
            r"\b(research|search|look up|find information|"
            r"explain|why|how does|what is|who is|latest)\b"
        ],
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The subject or question to research."
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "compare",
        "description": "Research and compare two subjects.",
        "triggers": [
            r"\b(compare|comparison|difference between|versus|vs)\b"
        ],
        "parameters": {
            "type": "object",
            "properties": {
                "topic_a": {"type": "string"},
                "topic_b": {"type": "string"}
            },
            "required": ["topic_a", "topic_b"]
        }
    },
    {
        "name": "calculate",
        "description": "Calculate a mathematical expression.",
        "triggers": [
            r"\b(calculate|compute|solve)\b",
            r"\d+\s*[\+\-\*/]\s*\d+"
        ],
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Mathematical expression."
                }
            },
            "required": ["expression"]
        }
    }
]


# ======================================================
# PYTHON TOOL EXECUTION
# ======================================================

def execute_tool(name, arguments):

    if name == "research":
        query = arguments["query"]
        return {
            "operation": "research",
            "query": query,
            "results": search_web(query)
        }

    if name == "compare":
        a = arguments["topic_a"]
        b = arguments["topic_b"]

        return {
            "operation": "comparison",
            "topic_a": a,
            "results_a": search_web(a),
            "topic_b": b,
            "results_b": search_web(b)
        }

    if name == "calculate":
        expression = arguments["expression"]

        try:
            return {
                "operation": "calculation",
                "expression": expression,
                "answer": calculate_expression(expression)
            }
        except Exception as error:
            return {"error": str(error)}

    return {"error": "Unknown tool."}


# ======================================================
# NEEDLE INITIALIZATION
# ======================================================

SYSTEM = """
You are the intent interpreter of a Python assistant.

Select the appropriate tool for the user's request.

Tools:
1. research
2. compare
3. calculate

Do not invent tool calls.
Do not search for ordinary greetings.
Use conversation history to understand references.
Return no tool call when no available tool is relevant.
"""

agent = needle.Needle(
    tools=TOOLS,
    system=SYSTEM
)


# ======================================================
# NEEDLE EXECUTION LOOP
# ======================================================

def serious(message):

    query = (
        "Conversation history:\n"
        + context()
        + "\n\nCurrent request:\n"
        + message
    )

    output = []

    try:
        response = agent.complete(query)

        for _ in range(5):

            if response.get("type") != "call":
                break

            calls = response.get("function_calls", [])

            if not calls:
                break

            for call in calls:
                name = call["name"]
                arguments = call.get("arguments", {})

                result = execute_tool(name, arguments)
                output.append(result)

            response = agent.complete(
                json.dumps(output[-len(calls):], ensure_ascii=False)
            )

        if not output:
            return (
                "Needle did not select a tool for this request. "
                "Try a more specific research, comparison or calculation request."
            )

        return compile_output(output)

    except Exception as error:
        return f"Needle error: {error}"


# ======================================================
# RESPONSE COMPILER
# ======================================================

def compile_output(results):

    answers = []

    for item in results:

        operation = item.get("operation")

        if operation == "calculation":
            answers.append(
                f"{item['expression']} = {item['answer']}"
            )

        elif operation == "research":
            answers.append(
                f"Research: {item['query']}\n\n"
                + format_results(item["results"])
            )

        elif operation == "comparison":
            answers.append(
                f"Comparison: {item['topic_a']} vs {item['topic_b']}\n\n"
                f"{item['topic_a']}:\n"
                + format_results(item["results_a"])
                + f"\n\n{item['topic_b']}:\n"
                + format_results(item["results_b"])
            )

        elif "error" in item:
            answers.append(item["error"])

    return "\n\n".join(answers)


# ======================================================
# MAIN ROUTER
# ======================================================

def respond(message):

    command = switch_mode(message)

    if command:
        return command

    if MODE == "CASUAL":
        answer = casual(message)

        if answer is None:
            answer = serious(message)

    else:
        answer = serious(message)

    remember(message, answer)

    return answer


# ======================================================
# TERMINAL
# ======================================================

def main():

    print("=" * 45)
    print("NEEDLE 3 ASSISTANT")
    print("=" * 45)
    print("Mode:", MODE)
    print("Commands: /casual, /serious, exit")
    print()

    while True:

        try:
            message = input("You: ").strip()

            if message.lower() in ("exit", "quit"):
                print("Assistant: Goodbye!")
                break

            if not message:
                continue

            answer = respond(message)

            print("\nAssistant:", answer)
            print()

        except KeyboardInterrupt:
            print("\nGoodbye!")
            break

        except Exception as error:
            print("Error:", error)


if __name__ == "__main__":
    main()
