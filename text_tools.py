#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unified text tool:
- decode: read binary and decode as UTF-8 (errors: replace/ignore)
- fix: repair mixed UTF-8 with embedded GBK segments; optional non-readable filter
- format: heuristically format noisy Copilot logs into readable groups

Examples:
  python text_tools.py decode -i test.bin -o out.txt --discard-errors
  python text_tools.py fix -i test.txt -o fixed.txt --prefer gbk -F
  python text_tools.py format -i fixed.txt -o formatted.txt -F
"""

from __future__ import annotations

import argparse
import re
import unicodedata as ud
from dataclasses import dataclass
from typing import List, Tuple


# ---------- Common helpers ----------

def filter_nonreadable(text: str, keep_newlines_tabs: bool = True) -> tuple[str, int]:
    """Remove control/zero-width chars. Keep printable; optionally keep \n\r\t."""
    zero_width = {"\u200b", "\u200c", "\u200d", "\ufeff"}
    out_chars: list[str] = []
    removed = 0
    for ch in text:
        if ch in zero_width:
            removed += 1
            continue
        if ch.isprintable():
            out_chars.append(ch)
            continue
        if keep_newlines_tabs and ch in "\n\r\t":
            out_chars.append(ch)
            continue
        removed += 1
    return "".join(out_chars), removed


# ---------- Subcommand: decode (binary -> UTF-8 text) ----------

def cmd_decode(args: argparse.Namespace) -> int:
    with open(args.input, "rb") as f:
        data = f.read()
    errors_mode = "ignore" if args.discard_errors else "replace"
    text = data.decode("utf-8", errors=errors_mode)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(text)
    print(
        "DecodeDone",
        f"bytes={len(data)}",
        f"chars={len(text)}",
        f"errors={errors_mode}",
        sep=" | ",
    )
    print(f"Written: {args.output}")
    return 0


# ---------- Subcommand: fix (mixed UTF-8/GBK) ----------

def is_valid_gbk_pair(b1: int, b2: int) -> bool:
    return 0x81 <= b1 <= 0xFE and 0x40 <= b2 <= 0xFE and b2 != 0x7F


def try_utf8_seq(data: bytes, i: int) -> int:
    if i >= len(data):
        return 0
    b0 = data[i]
    if 0x80 <= b0 <= 0xBF:
        return 0
    if 0xC2 <= b0 <= 0xDF:
        need = 2
    elif 0xE0 <= b0 <= 0xEF:
        need = 3
    elif 0xF0 <= b0 <= 0xF4:
        need = 4
    else:
        return 0
    if i + need > len(data):
        return 0
    for k in range(1, need):
        if not (0x80 <= data[i + k] <= 0xBF):
            return 0
    try:
        data[i : i + need].decode("utf-8", errors="strict")
        return need
    except UnicodeDecodeError:
        return 0


def can_peek_utf8_stably(data: bytes, start: int, min_ok_bytes: int = 6) -> bool:
    i = start
    consumed = 0
    n = len(data)
    while i < n and consumed < min_ok_bytes:
        b = data[i]
        if b < 0x80:
            i += 1
            consumed += 1
            continue
        l = try_utf8_seq(data, i)
        if l == 0:
            return False
        i += l
        consumed += l
    return consumed >= min_ok_bytes


@dataclass
class FixStats:
    utf8_bytes: int = 0
    gbk_bytes: int = 0
    ascii_bytes: int = 0


def fix_mixed_utf8_gbk(data: bytes, prefer: str = "utf8") -> tuple[str, FixStats]:
    assert prefer in ("utf8", "gbk")
    i = 0
    n = len(data)
    out: list[str] = []
    stats = FixStats()
    while i < n:
        b = data[i]
        if b < 0x80:
            out.append(chr(b))
            i += 1
            stats.ascii_bytes += 1
            continue
        l_utf8 = try_utf8_seq(data, i)
        l_gbk = 2 if (i + 1 < n and is_valid_gbk_pair(data[i], data[i + 1])) else 0
        if l_utf8 and not l_gbk:
            out.append(data[i : i + l_utf8].decode("utf-8"))
            stats.utf8_bytes += l_utf8
            i += l_utf8
            continue
        if l_gbk and not l_utf8:
            j = i
            consumed_any = False
            while j < n:
                if consumed_any and can_peek_utf8_stably(data, j):
                    break
                if j + 1 < n and is_valid_gbk_pair(data[j], data[j + 1]):
                    j += 2
                    consumed_any = True
                else:
                    if data[j] < 0x80:
                        j += 1
                        consumed_any = True
                    else:
                        j += 1
                        consumed_any = True
            chunk = data[i:j]
            out.append(chunk.decode("gbk", errors="replace"))
            stats.gbk_bytes += len(chunk)
            i = j
            continue
        if l_utf8 and l_gbk:
            if prefer == "utf8":
                out.append(data[i : i + l_utf8].decode("utf-8"))
                stats.utf8_bytes += l_utf8
                i += l_utf8
            else:
                out.append(data[i : i + 2].decode("gbk", errors="replace"))
                stats.gbk_bytes += 2
                i += 2
            continue
        out.append(bytes([b]).decode("latin-1"))
        i += 1
    return "".join(out), stats


def cmd_fix(args: argparse.Namespace) -> int:
    with open(args.input, "rb") as f:
        raw = f.read()
    text, stats = fix_mixed_utf8_gbk(raw, prefer=args.prefer)
    removed = 0
    if args.filter_nonreadable:
        text, removed = filter_nonreadable(text, keep_newlines_tabs=True)
    with open(args.output, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    print(
        "FixDone",
        f"bytes={len(raw)}",
        f"ascii={stats.ascii_bytes}",
        f"utf8_bytes={stats.utf8_bytes}",
        f"gbk_bytes={stats.gbk_bytes}",
        f"removed_nonreadable={removed}",
        sep=" | ",
    )
    print(f"Written: {args.output}")
    return 0


# ---------- Subcommand: format (readable groups) ----------

NOISE_CODEPOINTS = {
    0x00AF,  # ?
    0x00A9,  # ?
    0x00AB,  # ?
    0x00BB,  # ?
    0x00A2,  # ?
    0x00AC,  # ?
}


def strip_noise(text: str) -> str:
    out: list[str] = []
    for ch in text:
        cp = ord(ch)
        if cp in NOISE_CODEPOINTS:
            continue
        cat = ud.category(ch)
        if cat in ("Mn", "Me", "Cf"):
            continue
        if ch == "\u00A0":
            out.append(" ")
            continue
        out.append(ch)
    return "".join(out)


KNOWN_KEYS: List[str] = [
    "Name", "UserName", "IconGuid", "Id", "Service", "ServiceName", "TimeCreated", "Created",
    "Metadata", "IsThread", "ConversationMode", "Responders", "ExperimentalChatResponders",
    "CopilotTypeName", "TypeName", "IsArray", "ProviderMonikerName", "Version", "Source",
    "Relevance", "Member", "RequestId", "ReferenceTraits", "Key", "Value", "Language",
    "FilePath", "OriginalContentSelectionsFilePath", "Status", "FunctionId", "Function",
    "Arguments", "json", "Confirmation", "Result", "MessageId", "CorrelationId", "Context",
    "ValueContainer", "IsDocument", "IsEphemeral", "DisplayName", "Family", "Capabilities",
    "BillingType", "Endpoint", "State", "Terms", "RestrictedTo", "Multiplier", "UserSelectable",
    "Purposes", "DefaultPurposes", "Fallback", "InputTokens", "Encoding", "Quotas", "Timestamp",
    "ResetTime", "Usage", "Limit", "OverageAllowed", "FollowUps", "CanRetry", "SessionId",
    "AuthorName", "Agent", "Event", "Message", "Content",
]

KEY_RE = re.compile(r"(" + r"|".join(re.escape(k) for k in sorted(KNOWN_KEYS, key=len, reverse=True)) + r")")
GUID_RE = re.compile(r"\$?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
PATH_RE = re.compile(r"[A-Za-z]:\\[^\n\r\t]+|/[^\n\r\t]+")
VERSION_RE = re.compile(r"\d+(?:\.\d+){1,3}")


def parse_key_values(text: str) -> List[Tuple[str, str]]:
    pairs: List[Tuple[str, str]] = []
    n = len(text)
    hits = list(KEY_RE.finditer(text))
    if not hits:
        return pairs
    for idx, m in enumerate(hits):
        key = m.group(1)
        start_val = m.end()
        end_val = hits[idx + 1].start() if idx + 1 < len(hits) else n
        raw_val = text[start_val:end_val]
        val = cleanup_value(key, raw_val)
        if val:
            pairs.append((key, val))
    return pairs


def cleanup_value(key: str, raw_val: str) -> str:
    s = raw_val
    s = s.lstrip(" :#=\t\r\n")
    if key != "Content":
        s = s.replace("\r", " ").replace("\n", " ")
        s = re.sub(r"\s+", " ", s)
    s = re.sub(r"^\d+(?=[A-Z])", "", s)
    if key.lower().endswith("id") or key.lower().endswith("guid"):
        g = GUID_RE.search(s)
        if g:
            s = g.group(0).lstrip("$")
    if "FilePath" in key:
        p = PATH_RE.search(s)
        if p:
            s = p.group(0)
    if key == "Version":
        v = VERSION_RE.search(s)
        if v:
            s = v.group(0)
    return s.strip()


def groups_by_file(pairs: List[Tuple[str, str]]) -> List[List[Tuple[str, str]]]:
    groups: List[List[Tuple[str, str]]] = []
    cur: List[Tuple[str, str]] = []
    for k, v in pairs:
        if k == "OriginalContentSelectionsFilePath":
            if cur:
                groups.append(cur)
                cur = []
        cur.append((k, v))
    if cur:
        groups.append(cur)
    return groups


def format_groups(groups: List[List[Tuple[str, str]]]) -> str:
    out_lines: List[str] = []
    for gi, group in enumerate(groups):
        if gi > 0:
            out_lines.append("\n---\n")
        kv = dict(group)
        fp = kv.get("OriginalContentSelectionsFilePath") or kv.get("FilePath")
        if fp:
            out_lines.append(f"FilePath: {fp}")
        lang = kv.get("Language")
        if lang:
            out_lines.append(f"Language: {lang}")
        name = kv.get("Name") or kv.get("UserName")
        if name:
            out_lines.append(f"Name: {name}")
        for k, v in group:
            if k in ("OriginalContentSelectionsFilePath", "FilePath", "Language", "Name", "UserName", "Content"):
                continue
            if v:
                out_lines.append(f"{k}: {v}")
        content = kv.get("Content")
        if content:
            out_lines.append("Content:")
            for line in content.splitlines():
                out_lines.append(f"  {line}")
    return "\n".join(out_lines).strip() + "\n"


def cmd_format(args: argparse.Namespace) -> int:
    raw = open(args.input, "r", encoding="utf-8", errors="replace").read()
    removed = 0
    if args.filter_nonreadable:
        raw, removed = filter_nonreadable(raw, keep_newlines_tabs=True)
    raw = strip_noise(raw)
    pairs = parse_key_values(raw)
    groups = groups_by_file(pairs) if pairs else []
    formatted = format_groups(groups) if groups else raw
    with open(args.output, "w", encoding="utf-8", newline="\n") as f:
        f.write(formatted)
    print(f"FormatDone | groups={len(groups)} | removed_nonreadable={removed}")
    print(f"Written: {args.output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Unified text tools (decode/fix/format)")
    sp = p.add_subparsers(dest="cmd", required=True)

    p_decode = sp.add_parser("decode", help="Decode binary as UTF-8 text")
    p_decode.add_argument("-i", "--input", required=True)
    p_decode.add_argument("-o", "--output", required=True)
    p_decode.add_argument("--discard-errors", action="store_true", help="Ignore undecodable bytes (default replace)")
    p_decode.set_defaults(func=cmd_decode)

    p_fix = sp.add_parser("fix", help="Fix mixed UTF-8/GBK segments")
    p_fix.add_argument("-i", "--input", required=True)
    p_fix.add_argument("-o", "--output", required=True)
    p_fix.add_argument("--prefer", choices=["utf8", "gbk"], default="utf8")
    p_fix.add_argument("-F", "--filter-nonreadable", action="store_true")
    p_fix.set_defaults(func=cmd_fix)

    p_fmt = sp.add_parser("format", help="Format noisy Copilot logs")
    p_fmt.add_argument("-i", "--input", required=True)
    p_fmt.add_argument("-o", "--output", required=True)
    p_fmt.add_argument("-F", "--filter-nonreadable", action="store_true")
    p_fmt.set_defaults(func=cmd_format)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
