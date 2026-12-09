import math
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class Tool:
    id: str
    title: str
    description: str
    category: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    action: Callable
    settings: tuple[dict, ...] = field(default_factory=tuple)
    multiple: bool = False
    limitations: str = ""
    instructions: str = ""

    def public(self):
        return {
            "id": self.id, "title": self.title, "description": self.description,
            "category": self.category, "inputs": list(self.inputs), "outputs": list(self.outputs),
            "multiple": self.multiple, "settings": list(self.settings),
            "limitations": self.limitations, "instructions": self.instructions,
        }


def control(name, label, type, **attributes):
    return {"name": name, "label": label, "type": type, **attributes}


def number(name, label, default, min, max, *, step=1):
    return control(name, label, "number", default=default, min=min, max=max, step=step)


def choice(name, label, options, default):
    return control(name, label, "select", options=list(options), default=default)


def text(name, label, default="", required=False, placeholder=""):
    return control(name, label, "text", default=default, required=required, placeholder=placeholder)


def bounded_settings(schema, settings):
    if not isinstance(settings, dict):
        raise ValueError("Conversion settings must be an object.")
    expected = {option["name"] for option in schema}
    if settings.keys() - expected:
        raise ValueError("The selected tool does not accept one of the supplied settings.")
    values = {}
    for option in schema:
        name = option["name"]
        value = settings.get(name, option.get("default"))
        kind = option["type"]
        if kind == "number":
            valid_number = type(value) in (int, float) and math.isfinite(value)
            if not valid_number or not option["min"] <= value <= option["max"]:
                raise ValueError(f"{option['label']} must be between {option['min']} and {option['max']}.")
            if option.get("step", 1) == 1:
                if int(value) != value:
                    raise ValueError(f"{option['label']} must be a whole number.")
                value = int(value)
        elif kind == "select":
            if value not in option["options"]:
                raise ValueError(f"Select a valid {option['label'].lower()}.")
        elif kind == "checkbox":
            if not isinstance(value, bool):
                raise ValueError(f"{option['label']} needs a yes or no value.")
        elif not isinstance(value, str) or len(value) > 8192 or option.get("required") and not value.strip():
            raise ValueError(f"Enter a valid {option['label'].lower()}.")
        values[name] = value
    return values


def run_binary(name, arguments, message, *, timeout=75, cwd=None, env=None, restart_code=None):
    executable = shutil.which(name)
    if executable is None:
        raise ValueError(f"{name} is unavailable on this worker.")
    try:
        def invoke():
            return subprocess.run(
                [executable, *map(str, arguments)], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout,
                cwd=cwd, env=env, check=False,
            )

        result = invoke()
        if restart_code is not None and result.returncode == restart_code:
            result = invoke()
    except subprocess.TimeoutExpired:
        raise ValueError("The file exceeded the engine time limit.") from None
    except OSError:
        raise ValueError("The processing engine could not be started.") from None
    if result.returncode:
        raise ValueError(message)
    return result.stdout


def read_text(source: Path, encoding="utf-8-sig", limit=8 * 1024 * 1024):
    if source.stat().st_size > limit:
        raise ValueError("Text files for this tool are limited to 8 MiB.")
    try:
        decoded = source.read_bytes().decode(encoding)
    except UnicodeDecodeError:
        raise ValueError("The file is not valid for its selected text encoding.") from None
    if any(ord(char) < 32 and char not in "\t\n\r" for char in decoded):
        raise ValueError("The upload contains unsupported binary data.")
    return decoded
