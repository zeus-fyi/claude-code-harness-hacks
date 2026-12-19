#!/usr/bin/env python3
"""Control automatic invocation of the bundled claude-api skill."""
import argparse
import json
import os
from pathlib import Path
import stat
import tempfile


SKILL = "claude-api"
MANUAL = "user-invocable-only"
OVERRIDES = "skillOverrides"


class SettingsError(ValueError):
    """The requested edit cannot be applied safely."""


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SettingsError("Duplicate JSON key. Resolve it before editing.")
        result[key] = value
    return result


def reject_constant(_):
    raise SettingsError("Nonstandard JSON number.")


def read_settings(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}, None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise SettingsError("Use a regular settings file without links.")
    raw = path.read_bytes()
    settings = json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_constant)
    if not isinstance(settings, dict) or not isinstance(settings.get(OVERRIDES, {}), dict):
        raise SettingsError("Expected a settings object and a skillOverrides object.")
    if not isinstance(settings.get("disableBundledSkills", False), bool):
        raise SettingsError("Expected disableBundledSkills to be a boolean.")
    return settings, raw


def write_settings(path, settings, before):
    encoded = (json.dumps(settings, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(encoded)
            stream.flush()
            if before is None:
                # Atomic creation also rejects a concurrent creator.
                os.link(temp, path)
            else:
                info = path.lstat()
                if info.st_uid != os.geteuid():
                    raise SettingsError("Edit the file as its owner.")
                if read_settings(path)[1] != before:
                    raise SettingsError("Settings changed during the edit. Try again.")
                os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode) & 0o777)
                os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def configure(path, *, check=False, undo=False):
    settings, before = read_settings(path)
    overrides = settings.get(OVERRIDES, {})
    current = overrides.get(SKILL)
    if undo:
        if current != MANUAL:
            return "No manual-only entry to remove."
        del overrides[SKILL]
        if not overrides:
            del settings[OVERRIDES]
        message = "Removed the manual-only entry for claude-api."
    else:
        if current == "off":
            return "claude-api is already off."
        if current == MANUAL:
            return "claude-api already requires manual invocation."
        if SKILL in overrides:
            raise SettingsError("An explicit claude-api preference exists. Review it before editing.")
        if settings.get("disableBundledSkills"):
            return "Bundled skills are already disabled."
        if check:
            raise SettingsError("Automatic invocation is unrestricted in this file.")
        settings.setdefault(OVERRIDES, {})[SKILL] = MANUAL
        message = "Set claude-api to manual invocation only."
    write_settings(path, settings, before)
    if read_settings(path)[0] != settings:
        raise SettingsError("Could not verify the saved settings.")
    return message


def main():
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, default=Path(config_dir) / "settings.json",
                        help="Claude settings JSON file (default: CLAUDE_CONFIG_DIR or ~/.claude)")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="Check this file without writing")
    action.add_argument("--undo", action="store_true", help="Remove only a manual-only claude-api entry")
    args = parser.parse_args()
    try:
        print(configure(args.settings.expanduser(), check=args.check, undo=args.undo))
    except SettingsError as error:
        parser.exit(1, f"{error}\n")
    except (OSError, ValueError, RecursionError):
        parser.exit(2, "Could not read or write settings. Check permissions and JSON syntax.\n")


if __name__ == "__main__":
    main()
