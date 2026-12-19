import hashlib
import struct
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import patch


TEST_NOTICE = replace(patch.NOTICE, digest=hashlib.sha256(b"X" * 542).digest())


def image():
    """Small, synthetic AOT directory with an extra magic string in the code."""
    buf = bytearray(2048)
    buf[:6] = b"\x7fELF\x02\x01"
    buf[32:40] = b"BUNAOT01"
    buf[256:264] = b"BUNAOT01"
    struct.pack_into("<IIII", buf, 256 + 0xD0, 320, 64, 512, 1024)
    struct.pack_into("<III", buf, 580, 24, 542, 0x96ACA0)
    buf[792:1334] = b"X" * 542
    return buf


class PatchTests(unittest.TestCase):
    def test_locate_by_reference_with_decoy_magic(self):
        data = image()
        self.assertEqual(patch.locate(data, TEST_NOTICE), (580, 792))

    def test_unrecognized_notice(self):
        with self.assertRaises(patch.Unsupported):
            patch.locate(image())

    def test_ambiguous_pointer_and_broken_bounds(self):
        for pos, replacement in [
            (600, struct.pack("<III", 24, 542, 0x96ACA0)),
            (580, struct.pack("<I", 25)),
            (588, bytes(4)),
            (256 + 0xDC, struct.pack("<I", 128)),
            (256 + 0xD4, struct.pack("<I", 4096)),
        ]:
            with self.subTest(pos=pos):
                data = image()
                data[pos:pos + len(replacement)] = replacement
                with self.assertRaises(patch.Unsupported):
                    patch.locate(data, TEST_NOTICE)

    def test_multi_literal_install_and_utf16_code_units(self):
        data = image()
        # The supplementary character occupies two UTF-16 code units.
        raw = "A🔬BCD–EF".encode("utf-16-le")
        rule = patch.Literal("test text", 9, 0x1234, hashlib.sha256(raw).digest(),
                             2, ((3, 5), (7, 8)))
        struct.pack_into("<III", data, 600, 640, rule.units, rule.cache_hash)
        data[1408:1408 + len(raw)] = raw
        expected = data.copy()
        expected[584:592] = bytes(8)
        expected[792:1334] = bytes(542)
        expected[604:612] = struct.pack("<II", 6, 0)
        expected[1408:1408 + len(raw)] = "A🔬D–F".encode("utf-16-le") + bytes(6)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "source"
            out = Path(tmp) / "copy"
            src.write_bytes(data)
            patch.install(src, out, (TEST_NOTICE, rule))
            self.assertEqual(src.read_bytes(), data)
            self.assertEqual(out.read_bytes(), expected)

    def test_all_changes_required_before_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "source"
            out = Path(tmp) / "copy"
            src.write_bytes(image())
            with self.assertRaises(patch.Unsupported):
                patch.install(src, out, (TEST_NOTICE, *patch.VERIFICATION))
            self.assertFalse(out.exists())
            self.assertEqual(src.read_bytes(), image())

    def test_invalid_cuts_or_overlapping_edits(self):
        for cuts in [((0, 543),), ((2, 7), (5, 10)), ((4, 4),)]:
            with self.subTest(cuts=cuts), self.assertRaises(patch.Unsupported):
                patch.plan(image(), (replace(TEST_NOTICE, cuts=cuts),))
        with self.assertRaises(patch.Unsupported):
            patch.plan(image(), (TEST_NOTICE, TEST_NOTICE))

    def test_no_overwrite_or_partial_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "claude"
            source.write_bytes(image())
            saved = source.read_bytes()
            dst = Path(tmp) / "copy"
            with self.assertRaises(patch.Unsupported):
                patch.install(source, dst)
            self.assertFalse(dst.exists())
            for target in [source, Path(tmp) / "missing"]:
                dst.symlink_to(target)
                with self.assertRaises(FileExistsError):
                    patch.install(source, dst)
                self.assertTrue(dst.is_symlink())
                dst.unlink()
            with self.assertRaises(FileExistsError):
                patch.install(source, source)
            self.assertEqual(source.read_bytes(), saved)
            self.assertEqual(list(Path(tmp).iterdir()), [source])
