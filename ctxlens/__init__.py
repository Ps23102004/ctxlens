"""ctxlens - flamegraph for your context window.

Reads Claude Code session transcripts (~/.claude/projects/<slug>/<uuid>.jsonl)
and attributes context-window bytes to categories and tools, so you can see
what actually ate your context before compaction hit.

All "tokens" reported from raw text are an ESTIMATE: len(text) / 4. Real
ground-truth token counts (input_tokens, output_tokens,
cache_creation_input_tokens, cache_read_input_tokens) come straight from the
"usage" block the API attaches to assistant messages and are reported
separately - the two are never added together.
"""
from __future__ import annotations

import heapq
import itertools
import json
import math
from collections import defaultdict

CHARS_PER_TOKEN = 4  # crude estimate, see README "Limitations"
_tie = itertools.count()  # heap tie-breaker so tuples never compare on non-orderable fields


def est_tokens(chars: float) -> float:
    return chars / CHARS_PER_TOKEN


class Stats:
    """Mutable accumulator. One instance can absorb one file or thousands."""

    def __init__(self):
        self.category_chars = defaultdict(int)   # category -> total chars
        self.category_count = defaultdict(int)
        self.tool_chars = defaultdict(int)        # tool name -> total chars (tool_result only)
        self.tool_count = defaultdict(int)
        self.tool_sizes = defaultdict(list)       # tool name -> [chars, ...] for mean/p95
        self.top_results = []                     # min-heap of (chars, tie, tool, preview, path)
        self.usage_totals = defaultdict(float)    # real usage.* fields, summed
        self.usage_message_count = 0
        self.timeline = []                        # [(msg_idx, cumulative_est_tokens, cache_read_input_tokens|None)]
        self.n_messages = 0
        self.n_files = 0
        self.cumulative_est_tokens = 0.0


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


def _block_size(block):
    """Approximate char-size of one content block. Text blocks count their
    text; image/document blocks count their base64 payload (this is why a
    handful of screenshots can outweigh thousands of text tool results)."""
    if not isinstance(block, dict):
        return len(str(block))
    btype = block.get("type")
    if btype == "text":
        return len(block.get("text") or "")
    if btype in ("image", "document"):
        src = block.get("source")
        data = src.get("data") if isinstance(src, dict) else None
        if isinstance(data, str):
            return len(data)
        return len(json.dumps(block, default=str))
    return len(json.dumps(block, default=str))  # tool_reference, etc.


def _tool_result_size(content):
    """content may be a plain string or a list of content blocks (text,
    image, tool_reference, ...)."""
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(_block_size(b) for b in content)
    return 0


def process_file(path, stats: Stats):
    """Stream one transcript line-by-line into stats. Never loads the whole file."""
    tool_use_map = {}  # tool_use id -> (name, input_preview_str) -- local to this file/session

    for obj in iter_jsonl(path):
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
                chars = _tool_result_size(block.get("content"))
                stats.tool_chars[name] += chars
                stats.tool_count[name] += 1
                stats.tool_sizes[name].append(chars)
                stats.category_chars["tool_result"] += chars
                stats.category_count["tool_result"] += 1
                msg_chars += chars
                preview = inp_str[:100]
                heapq.heappush(stats.top_results, (chars, next(_tie), name, preview, path))
                if len(stats.top_results) > 10:
                    heapq.heappop(stats.top_results)

            elif btype in ("image", "document"):
                size = _block_size(block)
                stats.category_chars["images_documents"] += size
                stats.category_count["images_documents"] += 1
                msg_chars += size

        stats.cumulative_est_tokens += msg_chars / CHARS_PER_TOKEN

        usage = msg.get("usage")
        cache_read = None
        if isinstance(usage, dict):
            for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
                v = usage.get(k)
                if isinstance(v, (int, float)):
                    stats.usage_totals[k] += v
            stats.usage_message_count += 1
            cache_read = usage.get("cache_read_input_tokens")

        stats.timeline.append((stats.n_messages, stats.cumulative_est_tokens, cache_read))

    stats.n_files += 1


def build_report(stats: Stats) -> dict:
    """Turn accumulated Stats into a plain-dict report - the single source of
    truth reused by the text printer, --json, and --html."""
    total_tool_chars = sum(stats.tool_chars.values()) or 1
    tools = []
    for name, chars in stats.tool_chars.items():
        sizes = sorted(stats.tool_sizes[name])
        n = len(sizes)
        mean = chars / n if n else 0
        p95 = sizes[max(0, math.ceil(0.95 * n) - 1)] if n else 0
        tools.append({
            "name": name,
            "count": stats.tool_count[name],
            "chars": chars,
            "est_tokens": est_tokens(chars),
            "pct_of_tool_output": 100 * chars / total_tool_chars,
            "mean": mean,
            "p95": p95,
        })
    tools.sort(key=lambda t: -t["chars"])

    total_all_chars = sum(stats.category_chars.values()) or 1
    categories = []
    for cat, chars in stats.category_chars.items():
        categories.append({
            "category": cat,
            "chars": chars,
            "est_tokens": est_tokens(chars),
            "pct": 100 * chars / total_all_chars,
            "count": stats.category_count[cat],
        })
    categories.sort(key=lambda c: -c["chars"])

    top10 = sorted(stats.top_results, key=lambda t: -t[0])[:10]
    top10 = [
        {"chars": chars, "tool": name, "preview": preview, "est_tokens": est_tokens(chars), "file": path}
        for chars, _, name, preview, path in top10
    ]

    return {
        "n_files": stats.n_files,
        "n_messages": stats.n_messages,
        "total_chars": total_all_chars,
        "total_est_tokens": est_tokens(total_all_chars),
        "categories": categories,
        "tools": tools,
        "top10": top10,
        "usage_totals": dict(stats.usage_totals),
        "usage_message_count": stats.usage_message_count,
        "timeline": stats.timeline,
    }
