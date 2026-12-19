import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

import manual_claude_api as skill


class ManualSkillTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "settings.json"

    def test_only_the_target_changes_and_undo_restores_others(self):
        original = {"skillOverrides": {"my-research": "on", "other": "off"},
                    "env": {"UNRELATED": "synthetic"}, "theme": "dark"}
        self.path.write_text(json.dumps(original))
        self.path.chmod(0o600)
        skill.configure(self.path)
        result = json.loads(self.path.read_bytes())
        self.assertEqual(result["skillOverrides"].pop("claude-api"), "user-invocable-only")
        self.assertEqual(result, original)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        saved = self.path.stat().st_ino
        skill.configure(self.path)
        skill.configure(self.path, check=True)
        self.assertEqual(self.path.stat().st_ino, saved)
        skill.configure(self.path, undo=True)
        self.assertEqual(json.loads(self.path.read_bytes()), original)

    def test_creation_and_check(self):
        with self.assertRaises(skill.SettingsError):
            skill.configure(self.path, check=True)
        self.assertFalse(self.path.exists())
        skill.configure(self.path)
        self.assertEqual(json.loads(self.path.read_bytes()),
                         {"skillOverrides": {"claude-api": "user-invocable-only"}})
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        skill.configure(self.path, undo=True)
        self.assertEqual(json.loads(self.path.read_bytes()), {})

    def test_keep_stronger_settings(self):
        for config in ({"disableBundledSkills": True}, {"skillOverrides": {"claude-api": "off"}}):
            raw = json.dumps(config)
            self.path.write_text(raw)
            skill.configure(self.path)
            skill.configure(self.path, check=True)
            skill.configure(self.path, undo=True)
            self.assertEqual(self.path.read_text(), raw)

    def test_invalid_or_conflicting_input_untouched(self):
        for raw in ('bad', '[]', '{"key":1,"key":2}', '{"x":NaN}', '{"skillOverrides":null}',
                    '{"disableBundledSkills":"yes"}', '{"skillOverrides":{"claude-api":"on"}}'):
            with self.subTest(raw=raw):
                self.path.write_text(raw)
                with self.assertRaises(ValueError):
                    skill.configure(self.path)
                self.assertEqual(self.path.read_text(), raw)

    def test_links_untouched(self):
        other = self.path.with_name("other.json")
        self.path.symlink_to(other)
        with self.assertRaises(skill.SettingsError):
            skill.configure(self.path)
        self.assertFalse(other.exists())
        other.write_text("{}")
        with self.assertRaises(skill.SettingsError):
            skill.configure(self.path)
        self.path.unlink()
        os.link(other, self.path)
        with self.assertRaises(skill.SettingsError):
            skill.configure(self.path)
        self.assertEqual(other.read_text(), "{}")

    def test_changed_file_untouched(self):
        self.path.write_bytes(b'{"new":true}')
        with self.assertRaises(skill.SettingsError):
            skill.write_settings(self.path, {}, b'{}')
        self.assertEqual(self.path.read_bytes(), b'{"new":true}')

    def test_cli_uses_custom_config_and_keeps_values_private(self):
        private = "local-test-placeholder"
        self.path.write_text(json.dumps({"env": {"TEST": private}}))
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.path.parent))
        for flags, code in [(["--check"], 1), ([], 0), (["--check"], 0), (["--undo"], 0)]:
            proc = subprocess.run([sys.executable, skill.__file__, *flags], env=env,
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, code, proc.stderr)
            self.assertNotIn(private, proc.stdout + proc.stderr)
        self.assertEqual(json.loads(self.path.read_bytes()), {"env": {"TEST": private}})


if __name__ == "__main__":
    unittest.main()
