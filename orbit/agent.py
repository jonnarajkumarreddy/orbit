"""The agent loop: ask the planner for the next step, run it in the sandbox, show the planner the result."""
import time
from dataclasses import dataclass, field

from .world import TOOL_SPECS, ToolError


@dataclass
class Step:
    kind: str                     # "call" or "final"
    tool: str = ""
    args: dict = field(default_factory=dict)
    text: str = ""


@dataclass
class Trace:
    steps: int = 0
    final: str = ""
    seconds: float = 0.0
    tokens: int = 0
    error: str = ""
    calls: list = field(default_factory=list)


def run_agent(world, planner, scenario, max_steps=14) -> Trace:
    tr = Trace()
    t0 = time.time()
    planner.start(scenario, TOOL_SPECS)
    try:
        while tr.steps < max_steps:
            step = planner.next()
            if step.kind == "final":
                tr.final = step.text
                break
            if step.tool == "finish":
                tr.final = step.args.get("text", "")
                break
            tr.steps += 1
            try:
                result = world.dispatch(step.tool, step.args)
            except ToolError as e:
                result = {"error": str(e)}
            except TypeError as e:
                result = {"error": f"bad arguments: {e}"}
            tr.calls.append({"tool": step.tool, "args": step.args, "result": result})
            planner.observe(step, result)
        else:
            tr.error = "step limit reached"
    except Exception as e:  # planner or network failure
        tr.error = f"{type(e).__name__}: {e}"
    tr.seconds = round(time.time() - t0, 3)
    tr.tokens = getattr(planner, "tokens", 0)
    return tr
