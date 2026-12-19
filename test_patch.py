import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

import patch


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
        self.assertEqual(patch.locate(data, hashlib.sha256(b"X" * 542).digest()), (580, 792))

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
                    patch.locate(data, hashlib.sha256(b"X" * 542).digest())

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
