"""Реестр инструментов и валидация."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolSpec:
    name: str
    arg_name: str
    allowed: set[str]
    path: str  # "fast" | "governed"


TOOLS: dict[str, ToolSpec] = {
    "set_avatar":   ToolSpec("set_avatar",   "mood", {"happy", "sad", "angry", "neutral"}, "fast"),
    "play_sound":   ToolSpec("play_sound",   "name", {"laugh", "wow", "sigh", "applause"}, "governed"),
    "change_scene": ToolSpec("change_scene", "name", {"chatting", "gameplay", "brb"},        "governed"),
}


def validate(tool: str, arg: str) -> tuple[bool, str]:
    spec = TOOLS.get(tool)
    if spec is None:
        return False, f"unknown_tool:{tool}"
    if arg not in spec.allowed:
        return False, f"bad_arg:{tool}.{spec.arg_name}={arg}"
    return True, "ok"