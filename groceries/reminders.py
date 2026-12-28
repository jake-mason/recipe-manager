"""Shared macOS Reminders access via osascript.

Holds the AppleScript plumbing used by both the CLI (``groceries/import_groceries.py``)
and the web backend (``server/routers/groceries.py``): running osascript, escaping
string literals, and reading/writing the "Groceries" list. Reminders is treated as
the single source of truth for the live shopping list — there is no separate
sync-state store here, every function talks to the Reminders app directly.
"""

import logging
import subprocess
import sys
from dataclasses import dataclass
from typing import List, Set

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

DEFAULT_LIST_NAME = "Groceries"

# osascript blocks on the first-run macOS Automation permission dialog. Cap the
# wait so a missed/unanswered prompt fails fast with guidance instead of hanging.
OSASCRIPT_TIMEOUT_SECONDS = 60

# Field separator used to pack multiple parallel lists into one osascript return
# value (record separator — practically never appears in reminder text).
_FIELD_SEP = "\x1e"


@dataclass
class Reminder:
    id: str
    name: str
    body: str
    completed: bool


def _applescript_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _require_macos() -> None:
    if sys.platform != "darwin":
        raise OSError("Reminders access requires macOS (osascript is unavailable).")


def _run_osascript(script: str) -> str:
    logging.debug("Running osascript:\n%s", script)
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=OSASCRIPT_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"osascript timed out after {OSASCRIPT_TIMEOUT_SECONDS}s. This usually means "
            "the macOS Automation permission prompt is waiting for a response — look for "
            "the dialog (it can hide behind your editor) and click Allow, or grant access "
            "under System Settings → Privacy & Security → Automation, then re-run."
        )
    if result.returncode != 0:
        stderr = result.stderr.strip() or "osascript failed"
        logging.debug("osascript exited %d: %s", result.returncode, stderr)
        raise RuntimeError(stderr)
    return result.stdout.strip()


def verify_list_exists(list_name: str = DEFAULT_LIST_NAME) -> None:
    script = f"""
    tell application "Reminders"
        if not (exists list "{_applescript_escape(list_name)}") then
            error "Reminders list not found: {list_name}"
        end if
    end tell
    """
    _run_osascript(script)


def get_existing_reminder_names(list_name: str = DEFAULT_LIST_NAME) -> Set[str]:
    # Fetch names as a list in one shot to avoid O(n²) string concatenation in AppleScript.
    script = f"""
    tell application "Reminders"
        tell list "{_applescript_escape(list_name)}"
            set AppleScript's text item delimiters to linefeed
            set out to (name of (reminders whose completed is false)) as text
            set AppleScript's text item delimiters to ""
            return out
        end tell
    end tell
    """
    output = _run_osascript(script)
    if not output:
        return set()
    names = {line.strip() for line in output.splitlines() if line.strip()}
    return {name.casefold() for name in names}


def list_reminders(list_name: str = DEFAULT_LIST_NAME) -> List[Reminder]:
    """Return every reminder (complete and incomplete) currently in the list.

    Live read straight from Reminders — nothing is cached. A single osascript
    call collects id/name/body/completed for every reminder as four parallel
    newline-joined blocks, separated by a record-separator character. Notes can
    be ``missing value`` (no note) or contain embedded newlines, so a small
    ``sanitize`` handler coerces safely and collapses newlines before joining.
    """
    script = f"""
    on sanitize(v)
        try
            set t to v as text
        on error
            return ""
        end try
        set AppleScript's text item delimiters to (ASCII character 10)
        set t to (text items of t) as text
        set AppleScript's text item delimiters to (ASCII character 13)
        set t to (text items of t) as text
        set AppleScript's text item delimiters to ""
        return t
    end sanitize

    tell application "Reminders"
        tell list "{_applescript_escape(list_name)}"
            set idList to {{}}
            set nameList to {{}}
            set bodyList to {{}}
            set completedList to {{}}
            repeat with r in reminders
                set end of idList to (id of r as text)
                set end of nameList to my sanitize(name of r)
                set end of bodyList to my sanitize(body of r)
                set end of completedList to (completed of r as text)
            end repeat
            set AppleScript's text item delimiters to (ASCII character 10)
            set idText to idList as text
            set nameText to nameList as text
            set bodyText to bodyList as text
            set completedText to completedList as text
            set AppleScript's text item delimiters to ""
        end tell
    end tell
    return idText & "{_FIELD_SEP}" & nameText & "{_FIELD_SEP}" & bodyText & "{_FIELD_SEP}" & completedText
    """
    output = _run_osascript(script)
    if not output:
        return []

    blocks = output.split(_FIELD_SEP)
    if len(blocks) != 4:
        raise RuntimeError(f"Unexpected osascript output while listing reminders: {output!r}")
    id_blk, name_blk, body_blk, done_blk = blocks

    ids = id_blk.split("\n") if id_blk else []
    if not ids:
        return []
    names = name_blk.split("\n")
    bodies = body_blk.split("\n")
    dones = done_blk.split("\n")

    return [
        Reminder(id=i, name=n, body=b, completed=(d.strip() == "true"))
        for i, n, b, d in zip(ids, names, bodies, dones)
    ]


def complete_reminder(
    reminder_id: str,
    completed: bool = True,
    list_name: str = DEFAULT_LIST_NAME,
) -> None:
    """Set a reminder's completed state by id. Raises RuntimeError if not found."""
    id_esc = _applescript_escape(reminder_id)
    script = f"""
    tell application "Reminders"
        tell list "{_applescript_escape(list_name)}"
            set target to (first reminder whose id is "{id_esc}")
            set completed of target to {"true" if completed else "false"}
        end tell
    end tell
    """
    _run_osascript(script)


def delete_reminder(reminder_id: str, list_name: str = DEFAULT_LIST_NAME) -> None:
    """Delete a reminder by id. Raises RuntimeError if not found."""
    id_esc = _applescript_escape(reminder_id)
    script = f"""
    tell application "Reminders"
        tell list "{_applescript_escape(list_name)}"
            delete (first reminder whose id is "{id_esc}")
        end tell
    end tell
    """
    _run_osascript(script)


def add_ad_hoc_item(name: str, note: str = "", list_name: str = DEFAULT_LIST_NAME) -> str:
    """Create one reminder not tied to any recipe. Returns its new id."""
    name_esc = _applescript_escape(name)
    props = [f'name:"{name_esc}"']
    if note:
        props.append(f'body:"{_applescript_escape(note)}"')
    script = f"""
    tell application "Reminders"
        tell list "{_applescript_escape(list_name)}"
            set newReminder to make new reminder with properties {{{', '.join(props)}}}
            return id of newReminder as text
        end tell
    end tell
    """
    return _run_osascript(script)
