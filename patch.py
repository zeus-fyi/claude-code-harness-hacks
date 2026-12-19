#!/usr/bin/env python3
"""Make an independent Claude Code executable without the research notice."""
import argparse
import hashlib
import mmap
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile


# Bun AOT v1 stores two consecutive (offset, size) pairs relative to the header.
MAGIC = b"BUNAOT01"
DIRECTORY = 0xD0
SECTIONS = struct.Struct("<IIII")
REFERENCE = struct.Struct("<III")  # pool offset, byte count, cached string hash
WORD = struct.Struct("<I")
# Identify exactly one known ASCII paragraph without shipping the vendor text.
NOTICE_SIZE = 542
CACHE_HASH = 0x96ACA0
NOTICE_DIGEST = bytes.fromhex("523a5ff9573c734f995f13b42d8e0b3ea1d30c4c855f6282fbdaa7a52f110224")
MACH = b"\xcf\xfa\xed\xfe"
ELF = b"\x7fELF\x02\x01"
CODESIGN = "/usr/bin/codesign"


class Unsupported(ValueError):
    """The file does not match the supported native layout."""


def locate(data, digest=NOTICE_DIGEST):
    """Return file offsets of the unique matching reference and payload."""
    if data[:len(MACH)] != MACH and data[:len(ELF)] != ELF:
        raise Unsupported("Expected a native 64-bit Mach-O or little-endian ELF executable.")
    marker = struct.pack("<II", NOTICE_SIZE, CACHE_HASH)
    matches = []
    # x86 instructions can contain the magic as an immediate. Validate the directory.
    header = data.find(MAGIC)
    while header >= 0:
        directory = header + DIRECTORY
        header_next = data.find(MAGIC, header + len(MAGIC))
        if directory + SECTIONS.size > len(data):
            break
        table, size, pool, capacity = SECTIONS.unpack_from(data, directory)
        table += header
        pool += header
        header = header_next
        if not (directory + SECTIONS.size <= table < table + size <= pool < pool + capacity <= len(data)):
            continue
        pos = data.find(marker, table + WORD.size, table + size)
        while pos >= 0:
            entry = pos - WORD.size
            text = pool + WORD.unpack_from(data, entry)[0]
            if (entry - table) % WORD.size == 0 and text + NOTICE_SIZE <= pool + capacity:
                if hashlib.sha256(data[text:text + NOTICE_SIZE]).digest() == digest:
                    matches.append((entry, text))
            pos = data.find(marker, pos + 1, table + size)
    if len(matches) != 1:
        raise Unsupported(f"Expected one verified notice, found {len(matches)}. Check the build or use the original.")
    entry, text = matches[0]
    literal = data[text:text + NOTICE_SIZE]
    if data.find(literal) != text or data.find(literal, text + 1) >= 0:
        raise Unsupported("Multiple copies of the notice. No output written.")
    return entry, text


def install(source: Path, output: Path):
    if os.path.lexists(output):
        raise FileExistsError(f"Destination already exists: {output}")
    if not source.is_file() or not source.stat().st_size:
        raise Unsupported("Source must be a nonempty regular file.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        copy = Path(tmp) / "claude"
        shutil.copyfile(source, copy)
        copy.chmod(0o700)
        with copy.open("r+b") as stream, mmap.mmap(stream.fileno(), 0) as data:
            entry, text = locate(data)
            mac = data[:len(MACH)] == MACH
            if mac:
                if sys.platform != "darwin":
                    raise Unsupported("Build Mach-O copies on macOS for local code signing.")
                subprocess.run([CODESIGN, "--verify", "--strict", copy], check=True)
            # Retain the offset and every other literal. Reset the length and cached hash.
            data[entry + WORD.size:entry + REFERENCE.size] = bytes(REFERENCE.size - WORD.size)
            data[text:text + NOTICE_SIZE] = bytes(NOTICE_SIZE)
            data.flush()
        if mac:
            subprocess.run([
                CODESIGN, "--force", "--sign", "-", "--timestamp=none",
                "--identifier", "local.claude-code.no-research-notice",
                "--preserve-metadata=entitlements,flags,runtime", copy,
            ], check=True)
            subprocess.run([CODESIGN, "--verify", "--strict", copy], check=True)
        # Same-filesystem link publishes a complete file and never replaces a racing writer.
        os.link(copy, output)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="original native executable (default: claude on PATH)")
    cli.add_argument("--output", type=Path, default=Path.home() / ".local/bin/claude-no-notice",
                     help="new destination (default: ~/.local/bin/claude-no-notice)")
    cli.add_argument("--check", action="store_true", help="inspect source compatibility without writing files")
    args = cli.parse_args()
    try:
        source = args.source or shutil.which("claude")
        if not source:
            raise Unsupported("No claude in PATH. Pass --source.")
        source = Path(source).expanduser().resolve(strict=True)
        if args.check:
            if not source.is_file() or not source.stat().st_size:
                raise Unsupported("Source must be a nonempty regular file.")
            with source.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                locate(data)
            print("Found exactly one compatible research notice.")
        else:
            output = args.output.expanduser().absolute()
            install(source, output)
            print(f"Created {output}")
    except (Unsupported, OSError, subprocess.CalledProcessError) as exc:
        cli.exit(1, f"Patch failed: {exc}\n")


if __name__ == "__main__":
    main()
