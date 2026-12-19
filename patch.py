#!/usr/bin/env python3
"""Create a Claude Code copy without the research notice and, optionally, verification restrictions."""
import argparse
from dataclasses import dataclass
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


@dataclass(frozen=True)
class Literal:
    name: str
    units: int
    cache_hash: int
    digest: bytes
    width: int
    # Half-open ranges of code units in the verified, original literal.
    cuts: tuple[tuple[int, int], ...]

    @property
    def size(self):
        return self.units * self.width

    def shortened(self, raw):
        if len(raw) != self.size or hashlib.sha256(raw).digest() != self.digest:
            raise Unsupported(f"Unexpected content in {self.name}.")
        kept = bytearray()
        cursor = 0
        for start, end in self.cuts:
            if not cursor <= start < end <= self.units:
                raise Unsupported(f"Invalid range for {self.name}.")
            kept.extend(raw[cursor * self.width:start * self.width])
            cursor = end
        kept.extend(raw[cursor * self.width:])
        return bytes(kept)


NOTICE = Literal("research notice", NOTICE_SIZE, CACHE_HASH, NOTICE_DIGEST, 1, ((0, NOTICE_SIZE),))
VERIFICATION = (
    # Keep the guidance about decisions and narration. Drop the restriction
    # on re-deriving facts, its extra list comma, and the survey restriction.
    Literal("derivation guidance", 277, 0x9EF569,
            bytes.fromhex("4e4e48fb23ceb764b0bfb78bc43ad0809284a1bd080f32264bb4826251e8ca38"),
            1, ((53, 110), (158, 159), (199, 277))),
    # Keep the instructions for unbiased review and briefing a new agent.
    Literal("Agent tool guidance", 1646, 0x33C8C6,
            bytes.fromhex("4fec66b3758e54099d06671935a0560cf75ec935cb61a644de3faebacf65bb70"),
            2, ((967, 1012), (1130, 1240))),
    # The alternate delegation text has two bullets about duplicate checks.
    Literal("alternate delegation guidance", 1433, 0x9AC254,
            bytes.fromhex("da6a3d3d6713939f97f26056a310306615737a803831fded7a6f0db975ff0b3b"),
            2, ((690, 1080),)),
)


def locate(data, rule=NOTICE):
    """Return file offsets of the unique matching reference and payload."""
    if data[:len(MACH)] != MACH and data[:len(ELF)] != ELF:
        raise Unsupported("Expected a native 64-bit Mach-O or little-endian ELF executable.")
    marker = struct.pack("<II", rule.units, rule.cache_hash)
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
            if (entry - table) % WORD.size == 0 and text + rule.size <= pool + capacity:
                if hashlib.sha256(data[text:text + rule.size]).digest() == rule.digest:
                    matches.append((entry, text))
            pos = data.find(marker, pos + 1, table + size)
    if len(matches) != 1:
        raise Unsupported(f"Expected one verified {rule.name}, found {len(matches)}. Use the original supported build.")
    entry, text = matches[0]
    literal = data[text:text + rule.size]
    if data.find(literal) != text or data.find(literal, text + 1) >= 0:
        raise Unsupported(f"Multiple copies of {rule.name}. No output written.")
    return entry, text


def plan(data, rules):
    """Validate the complete set of originals before changing any bytes."""
    edits = []
    for rule in rules:
        entry, text = locate(data, rule)
        kept = rule.shortened(data[text:text + rule.size])
        # Keep the pool offset. A zero cache field lets Bun hash the new text.
        edits.append((entry + WORD.size, struct.pack("<II", len(kept) // rule.width, 0)))
        edits.append((text, kept.ljust(rule.size, b"\0")))
    edits.sort()
    for (start, replacement), (following, _) in zip(edits, edits[1:]):
        if start + len(replacement) > following:
            raise Unsupported("Overlapping changes. No output written.")
    return edits


def install(source: Path, output: Path, rules=(NOTICE,)):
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
            edits = plan(data, rules)
            mac = data[:len(MACH)] == MACH
            if mac:
                if sys.platform != "darwin":
                    raise Unsupported("Build Mach-O copies on macOS for local code signing.")
                subprocess.run([CODESIGN, "--verify", "--strict", copy], check=True)
            for start, replacement in edits:
                data[start:start + len(replacement)] = replacement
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
    cli.add_argument("--output", type=Path, help="new destination under ~/.local/bin by default")
    cli.add_argument("--independent-verification", action="store_true",
                     help="also remove guidance against re-derivation, exhaustive surveys and independent checks")
    cli.add_argument("--check", action="store_true", help="inspect source compatibility without writing files")
    args = cli.parse_args()
    rules = (NOTICE, *VERIFICATION) if args.independent_verification else (NOTICE,)
    default_name = "claude-independent" if args.independent_verification else "claude-no-notice"
    try:
        source = args.source or shutil.which("claude")
        if not source:
            raise Unsupported("No claude in PATH. Pass --source.")
        source = Path(source).expanduser().resolve(strict=True)
        if args.check:
            if not source.is_file() or not source.stat().st_size:
                raise Unsupported("Source must be a nonempty regular file.")
            with source.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                plan(data, rules)
            print("Verified " + ", ".join(rule.name for rule in rules) + ".")
        else:
            output = (args.output or Path.home() / ".local/bin" / default_name).expanduser().absolute()
            install(source, output, rules)
            print(f"Created {output}")
    except (Unsupported, OSError, subprocess.CalledProcessError) as exc:
        cli.exit(1, f"Patch failed: {exc}\n")


if __name__ == "__main__":
    main()
