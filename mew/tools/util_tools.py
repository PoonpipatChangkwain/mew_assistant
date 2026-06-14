"""Utility tools: current time/date and a safe calculator (FR-4, Q2=D)."""

from __future__ import annotations

import ast
import datetime as _dt
import operator
from typing import Any

from .registry import Tool, ToolError, tool_spec

# -- now -----------------------------------------------------------------------

def _now_handler(_args: dict[str, Any]) -> str:
    now = _dt.datetime.now().astimezone()
    return now.strftime("%Y-%m-%d %H:%M:%S %Z (%A)")


NOW_TOOL = Tool(
    name="now",
    description="คืนค่าวันที่และเวลาปัจจุบันของเครื่อง (พร้อมวันในสัปดาห์)",
    parameters=tool_spec("now", "no arguments", properties={}),
    handler=_now_handler,
    dangerous=False,
)

# -- calc ----------------------------------------------------------------------

_ALLOWED_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_ALLOWED_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _safe_eval(node: ast.AST) -> float:
    """Evaluate a math-only AST. Rejects names, calls, attributes (no code exec)."""
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        raise ToolError("รองรับเฉพาะตัวเลข")
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        return _ALLOWED_BINOPS[type(node.op)](_safe_eval(node.left), _safe_eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        return _ALLOWED_UNARY[type(node.op)](_safe_eval(node.operand))
    raise ToolError("นิพจน์ไม่ปลอดภัยหรือไม่รองรับ (รองรับเฉพาะ + - * / // % **)")


def _calc_handler(args: dict[str, Any]) -> str:
    expr = str(args.get("expression", "")).strip()
    if not expr:
        raise ToolError("ต้องใส่ expression นะพี่")
    if len(expr) > 200:
        raise ToolError("นิพจน์ยาวเกินไป")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise ToolError(f"นิพจน์ผิดรูปแบบ: {exc.msg}") from exc
    result = _safe_eval(tree)
    return f"{expr} = {result}"


CALC_TOOL = Tool(
    name="calc",
    description="คำนวณนิพจน์คณิตศาสตร์อย่างปลอดภัย (บวก ลบ คูณ หาร ยกกำลัง)",
    parameters=tool_spec(
        "calc",
        "evaluate a math expression",
        properties={
            "expression": {
                "type": "string",
                "description": "นิพจน์คณิตศาสตร์ เช่น '2 * (3 + 4)'",
            }
        },
        required=["expression"],
    ),
    handler=_calc_handler,
    dangerous=False,
)
