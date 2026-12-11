import ast
import operator
from dataclasses import dataclass
from datetime import datetime
from typing import Callable


@dataclass
class Tool:
    name: str
    description: str
    risk: str  # read_only | local_write | external_action | sensitive
    handler: Callable


_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub,
    ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.Pow: operator.pow, ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv,
    ast.USub: operator.neg, ast.UAdd: operator.pos
}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("Exponent too large.")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("Unsupported expression.")


def calculate(expression):
    return _eval(ast.parse(str(expression), mode="eval"))


def current_time():
    return datetime.now().isoformat(timespec="seconds")


class ToolRegistry:
    def __init__(self):
        self.tools = {}
        self.register(Tool(
            "current_time", "Return the local date and time.",
            "read_only", current_time
        ))
        self.register(Tool(
            "calculate", "Safely evaluate an arithmetic expression.",
            "read_only", calculate
        ))

    def register(self, tool):
        self.tools[tool.name] = tool

    def list_tools(self):
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "risk": tool.risk
            }
            for tool in self.tools.values()
        ]

    def execute(
        self,
        name,
        args=None,
        permissions=None,
        confirmed=False
    ):
        if name not in self.tools:
            raise KeyError("Tool not found.")
        tool = self.tools[name]
        permissions = permissions or {}
        if (
            tool.risk == "read_only"
            and not permissions.get("allow_read_only_tools", True)
        ):
            raise PermissionError("Read-only tools are disabled.")
        if (
            tool.risk == "local_write"
            and not permissions.get("allow_local_memory_write", True)
        ):
            raise PermissionError("Local writes are disabled.")
        if (
            tool.risk in {"external_action", "sensitive"}
            and not confirmed
        ):
            raise PermissionError("This action requires user confirmation.")
        return tool.handler(**(args or {}))
