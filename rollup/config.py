"""Reads, checks and writes config/processes.json."""

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = ROOT / "config" / "processes.json"
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CHOICES = {
    "mode": ["label", "table_column"],
    "occurrence": ["first", "last", "sum"],
    "aggregate": ["total_row", "sum_rows"],
}


class ConfigError(Exception):
    """Something in the configuration is wrong. The text is shown to the user."""


def _check_field(field, where: str) -> None:
    if not isinstance(field, dict) or not str(field.get("name") or "").strip():
        raise ConfigError(f'{where}: every field needs a "name".')
    where = f'{where}, field "{field["name"]}"'
    for key, allowed in CHOICES.items():
        if field.get(key, allowed[0]) not in allowed:
            raise ConfigError(f'{where}: "{key}" has to be one of {", ".join(allowed)}.')
    needed = "column_header" if field.get("mode") == "table_column" else "label"
    if not str(field.get(needed) or "").strip():
        raise ConfigError(f'{where}: "{needed}" is missing.')


def check_process(key: str, process) -> None:
    where = f'Process "{key}"'
    if not isinstance(process, dict):
        raise ConfigError(f"{where} has to be an object.")
    if not any(str(process.get(name) or "").strip() for name in ("match_text", "subject_contains", "sender_contains")):
        raise ConfigError(f'{where} needs "subject_contains", "match_text" or "sender_contains" to find its emails.')
    fields = process.get("fields")
    if not isinstance(fields, list) or not fields:
        raise ConfigError(f"{where} has no fields.")
    for field in fields:
        _check_field(field, where)
    names = [field["name"] for field in fields]
    if len(set(names)) != len(names):
        raise ConfigError(f"{where} has two fields with the same name.")
    if process.get("repeat", "sum") not in ("sum", "last"):
        raise ConfigError(f'{where}: "repeat" has to be sum or last.')
    days = process.get("days", WEEKDAYS)
    if not isinstance(days, list) or not days or set(days) - set(WEEKDAYS):
        raise ConfigError(f'{where}: "days" is a list of {", ".join(WEEKDAYS)}.')


def load(path: Path = DEFAULT) -> dict[str, dict]:
    """All processes by their key."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as error:
        raise ConfigError(f"{path} is not valid JSON: line {error.lineno}, {error.msg}.") from error
    processes = data.get("processes") if isinstance(data, dict) else None
    if not isinstance(processes, dict):
        raise ConfigError(f'{path} needs an object "processes".')
    for key, process in processes.items():
        check_process(key, process)
    return processes


def save(processes: dict[str, dict], path: Path = DEFAULT) -> None:
    for key, process in processes.items():
        check_process(key, process)
    path.parent.mkdir(parents=True, exist_ok=True)
    # First write everything to a second file, so that a crash never leaves half a configuration
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps({"processes": processes}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(draft, path)


def make_key(name: str, taken=()) -> str:
    """ "Claim Scrub" -> "claim_scrub", or "claim_scrub_2" if that exists."""
    base = re.sub(r"\W+", "_", name.casefold()).strip("_") or "process"
    key, count = base, 2
    while key in taken:
        key, count = f"{base}_{count}", count + 1
    return key
