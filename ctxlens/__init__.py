"""ctxlens - flamegraph for your context window.

Reads Claude Code session transcripts (~/.claude/projects/<slug>/<uuid>.jsonl)
and attributes transcript bytes to categories and tools, so you can see what
actually filled the transcript before compaction hit.

Two things this module is careful NOT to conflate:

1. Estimated vs. real tokens. All "estimated tokens" come from raw text via
   len(text) / 4 (see CHARS_PER_TOKEN below) and are clearly labeled as an
   estimate. Real ground-truth token counts (input_tokens, output_tokens,
   cache_creation_input_tokens, cache_read_input_tokens) come straight from
   the "usage" block the API attaches to assistant messages and are
   accumulated into a separate total (usage_totals) - the two are never
   added together.

2. Transcript volume vs. context window. A transcript can span multiple
   compactions, each of which drops most of the prior history from the
   live window. Summing chars/tokens across an entire file is therefore a
   measure of TOTAL TRANSCRIPT VOLUME (everything ever written to disk for
   this session), not the size of any single context window - a session
   that compacted five times never held all of that volume in one window
   at once. Compaction events (type == "system", subtype ==
   "compact_boundary") are detected and recorded in Stats.compactions so
   callers can flag this; the per-message `timeline` is the closest thing
   here to actual window-occupancy over time.

Also: base64 payloads (images/documents, and image tool_results such as
screenshots) are NOT prose and do not tokenize at anything like chars/4 -
the API tokenizes images from pixel dimensions, not character count. Those
chars are tracked separately (category_base64_chars / tool_base64_chars)
and excluded from every "estimated tokens" figure; they're still reported
as raw chars, since byte size is a real and meaningful cost even when it
isn't a token count.
"""
from __future__ import annotations

import heapq
import itertools
import json
import math
from collections import defaultdict

CHARS_PER_TOKEN = 4  # crude estimate for TEXT content only, see README "Limitations"
_tie = itertools.count()  # heap tie-breaker so tuples never compare on non-orderable fields


def est_tokens(chars: float) -> float:
    """chars/4, and only ever meaningful for text-like content - never call
    this on a base64 byte count."""
    return max(chars, 0) / CHARS_PER_TOKEN


class Stats:
    """Mutable accumulator. One instance can absorb one file or thousands."""

    def __init__(self):
        self.category_chars = defaultdict(int)         # category -> total chars (text + base64)
        self.category_base64_chars = defaultdict(int)  # category -> chars that are base64 payload
        self.category_count = defaultdict(int)
        self.tool_chars = defaultdict(int)              # tool name -> total chars (tool_result only)
        self.tool_base64_chars = defaultdict(int)       # tool name -> base64 portion of the above
        self.tool_count = defaultdict(int)
        self.tool_sizes = defaultdict(list)             # tool name -> [chars, ...] for mean/p95
        self.top_results = []                           # min-heap of (chars, tie, tool, preview, path, base64_chars)
        self.usage_totals = defaultdict(float)          # real usage.* fields, summed
        self.usage_message_count = 0
        self.timeline = []                              # [(msg_idx, cumulative_chars, cache_read_input_tokens|None)]
        self.compactions = []                            # [{msg_index, pre_tokens, post_tokens, dropped_tokens}]
        self.n_messages = 0
        self.n_files = 0
        self.cumulative_chars = 0.0


def iter_jsonl(path):
    """Yield parsed dicts from a jsonl file, silently skipping bad lines."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except (json.JSONDecodeError, ValueError):
                continue


def _block_size_and_base64(block):
    """Return (chars, base64_chars) for one content block. Text-like blocks
    return (n, 0); image/document blocks return (n, n) since their whole
    payload is base64 and not a text/token estimate candidate."""
    if not isinstance(block, dict):
        s = len(str(block))
        return s, 0
    btype = block.get("type")
    if btype == "text":
        return len(block.get("text") or ""), 0
    if btype in ("image", "document"):
        src = block.get("source")
        data = src.get("data") if isinstance(src, dict) else None
        n = len(data) if isinstance(data, str) else len(json.dumps(block, default=str))
        return n, n
    n = len(json.dumps(block, default=str))  # tool_reference, etc. - small, treated as text-like
    return n, 0


def _tool_result_size(content):
    """content may be a plain string or a list of content blocks (text,
    image, tool_reference, ...). Returns (chars, base64_chars)."""
    if isinstance(content, str):
        return len(content), 0
    if isinstance(content, list):
        chars = base64_chars = 0
        for b in content:
            c, b64 = _block_size_and_base64(b)
            chars += c
            base64_chars += b64
        return chars, base64_chars
    return 0, 0


def process_file(path, stats: Stats):
    """Stream one transcript line-by-line into stats. Never loads the whole file."""
    tool_use_map = {}  # tool_use id -> (name, input_preview_str) -- local to this file/session

    for obj in iter_jsonl(path):
        if obj.get("type") == "system" and obj.get("subtype") == "compact_boundary":
            meta = obj.get("compactMetadata") or {}
            stats.compactions.append({
                "msg_index": stats.n_messages,
                "pre_tokens": meta.get("preTokens"),
                "post_tokens": meta.get("postTokens"),
                "dropped_tokens": meta.get("cumulativeDroppedTokens"),
            })
            continue

        msg = obj.get("message")
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        content = msg.get("content")
        if isinstance(content, list):
            blocks = content
        elif isinstance(content, str):
            blocks = [{"type": "text", "text": content}]
        else:
            blocks = []

        stats.n_messages += 1
        msg_chars = 0

        for block in blocks:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")

            if btype == "text":
                text = block.get("text") or ""
                cat = "assistant_text" if role == "assistant" else "user_text"
                stats.category_chars[cat] += len(text)
                stats.category_count[cat] += 1
                msg_chars += len(text)

            elif btype == "thinking":
                text = block.get("thinking") or block.get("text") or ""
                stats.category_chars["thinking"] += len(text)
                stats.category_count["thinking"] += 1
                msg_chars += len(text)

            elif btype == "tool_use":
                name = block.get("name") or "unknown"
                try:
                    inp_str = json.dumps(block.get("input") or {}, default=str)
                except (TypeError, ValueError):
                    inp_str = str(block.get("input"))
                tool_use_map[block.get("id")] = (name, inp_str)
                stats.category_chars["tool_use_input"] += len(inp_str)
                stats.category_count["tool_use_input"] += 1
                msg_chars += len(inp_str)

            elif btype == "tool_result":
                name, inp_str = tool_use_map.get(block.get("tool_use_id"), ("unknown", ""))
                chars, base64_chars = _tool_result_size(block.get("content"))
                stats.tool_chars[name] += chars
                stats.tool_base64_chars[name] += base64_chars
                stats.tool_count[name] += 1
                stats.tool_sizes[name].append(chars)
                stats.category_chars["tool_result"] += chars
                stats.category_base64_chars["tool_result"] += base64_chars
                stats.category_count["tool_result"] += 1
                msg_chars += chars
                preview = inp_str[:100]
                heapq.heappush(stats.top_results, (chars, next(_tie), name, preview, path, base64_chars))
                if len(stats.top_results) > 10:
                    heapq.heappop(stats.top_results)

            elif btype in ("image", "document"):
                size, base64_size = _block_size_and_base64(block)
                stats.category_chars["images_documents"] += size
                stats.category_base64_chars["images_documents"] += base64_size
                stats.category_count["images_documents"] += 1
                msg_chars += size

        stats.cumulative_chars += msg_chars

        usage = msg.get("usage")
        cache_read = None
        if isinstance(usage, dict):
            for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
                v = usage.get(k)
                if isinstance(v, (int, float)):
                    stats.usage_totals[k] += v
            stats.usage_message_count += 1
            cache_read = usage.get("cache_read_input_tokens")

        stats.timeline.append((stats.n_messages, stats.cumulative_chars, cache_read))

    stats.n_files += 1


def build_report(stats: Stats) -> dict:
    """Turn accumulated Stats into a plain-dict report - the single source of
    truth reused by the text printer, --json, and --html.

    est_tokens fields throughout are computed from (chars - base64_chars):
    base64 payloads are excluded from every token estimate, and reported
    separately as base64_chars. pct fields are always a share of raw chars
    (bytes) - a well-defined, tokenization-independent measure - and each
    is documented with its own denominator rather than assumed comparable
    to any other percentage in the report.
    """
    total_tool_chars = sum(stats.tool_chars.values()) or 1
    tools = []
    for name, chars in stats.tool_chars.items():
        sizes = sorted(stats.tool_sizes[name])
        n = len(sizes)
        mean = chars / n if n else 0
        p95 = sizes[max(0, math.ceil(0.95 * n) - 1)] if n else 0
        base64_chars = stats.tool_base64_chars[name]
        tools.append({
            "name": name,
            "count": stats.tool_count[name],
            "chars": chars,
            "base64_chars": base64_chars,
            "est_tokens": est_tokens(chars - base64_chars),
            "pct_of_tool_result_chars": 100 * chars / total_tool_chars,
            "mean": mean,
            "p95": p95,
        })
    tools.sort(key=lambda t: -t["chars"])

    total_all_chars = sum(stats.category_chars.values()) or 1
    total_base64_chars = sum(stats.category_base64_chars.values())
    categories = []
    for cat, chars in stats.category_chars.items():
        base64_chars = stats.category_base64_chars[cat]
        categories.append({
            "category": cat,
            "chars": chars,
            "base64_chars": base64_chars,
            "est_tokens": est_tokens(chars - base64_chars),
            "pct_of_transcript_chars": 100 * chars / total_all_chars,
            "count": stats.category_count[cat],
        })
    categories.sort(key=lambda c: -c["chars"])

    top10 = sorted(stats.top_results, key=lambda t: -t[0])[:10]
    top10 = [
        {
            "chars": chars,
            "tool": name,
            "preview": preview,
            "base64_chars": base64_chars,
            "est_tokens": est_tokens(chars - base64_chars),
            "file": path,
        }
        for chars, _, name, preview, path, base64_chars in top10
    ]

    return {
        "n_files": stats.n_files,
        "n_messages": stats.n_messages,
        "total_chars": total_all_chars,
        "total_base64_chars": total_base64_chars,
        "total_est_tokens": est_tokens(total_all_chars - total_base64_chars),
        "categories": categories,
        "tools": tools,
        "top10": top10,
        "usage_totals": dict(stats.usage_totals),
        "usage_message_count": stats.usage_message_count,
        "timeline": stats.timeline,
        "compactions": stats.compactions,
    }
