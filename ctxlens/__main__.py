"""CLI entry point: python3 -m ctxlens [transcript.jsonl] [--all] [--html out.html] [--json]"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

from . import Stats, build_report, process_file

PROJECTS_DIR = os.path.expanduser("~/.claude/projects")

BLOCKS = " ▁▂▃▄▅▆▇█"
COMPACTION_MARK = "✕"  # ✕


def color(code, s, enabled):
    return f"\033[{code}m{s}\033[0m" if enabled else s


def find_latest_transcript():
    files = glob.glob(os.path.join(PROJECTS_DIR, "**", "*.jsonl"), recursive=True)
    if not files:
        return None
    return max(files, key=os.path.getmtime)


def find_all_transcripts():
    return sorted(glob.glob(os.path.join(PROJECTS_DIR, "**", "*.jsonl"), recursive=True))


def sparkline(values, width=60, marks=None):
    """marks: raw indices (same domain as `values`' positions) to flag with
    COMPACTION_MARK instead of a normal block char - e.g. compaction events."""
    if not values:
        return ""
    n = len(values)
    step = max(1, n // width)
    marked_buckets = {m // step for m in (marks or [])}
    reduced = [values[i] for i in range(0, n, step)][:width]
    lo, hi = min(reduced), max(reduced)
    rng = (hi - lo) or 1
    out = []
    for bucket_i, v in enumerate(reduced):
        if bucket_i in marked_buckets:
            out.append(COMPACTION_MARK)
        else:
            out.append(BLOCKS[int((v - lo) / rng * (len(BLOCKS) - 1))])
    return "".join(out)


def fmt_bytes_as_tokens(n):
    n = int(n)
    if n >= 1_000_000:
        return f"{n/1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}k"
    return str(n)


def print_report(report, use_color, title, is_all):
    c = use_color
    bold = "1"
    print(color(bold, f"=== ctxlens: {title} ===", c))
    print(f"messages: {report['n_messages']}   files: {report['n_files']}")
    if not is_all:
        print("(single-session view - illustrative of ONE session, not a general claim; use --all for that)")

    n_compactions = len(report["compactions"])
    compaction_note = f" across {n_compactions} compaction(s)" if n_compactions else " (no compactions detected)"
    print(f"transcript volume: {report['total_chars']:,} chars attributed{compaction_note} "
          f"-- NOT a live context-window size, see below and README Limitations")
    print(f"  of which {report['total_base64_chars']:,} chars are base64 payload (images/screenshots), "
          f"excluded from the token estimate below")
    print(f"  text-like chars: ~{fmt_bytes_as_tokens(report['total_est_tokens'])} estimated tokens (text/4)")

    print()
    print(color(bold, "-- by category: % is share of transcript chars (bytes), not tokens --", c))
    print(f"{'category':<20}{'chars':>12}{'base64':>12}{'est tokens':>12}{'%chars':>8}{'count':>8}")
    for cat in report["categories"]:
        note = ""
        if cat["chars"] == 0 and cat["count"] > 0:
            note = "  (text not stored in transcript)"
        elif cat["base64_chars"] > 0 and cat["base64_chars"] == cat["chars"]:
            note = "  (100% base64 - not a token estimate)"
        print(f"{cat['category']:<20}{cat['chars']:>12,}{cat['base64_chars']:>12,}"
              f"{fmt_bytes_as_tokens(cat['est_tokens']):>12}{cat['pct_of_transcript_chars']:>7.1f}%"
              f"{cat['count']:>8,}{note}")

    print()
    print(color(bold, "-- by tool (tool_result content only); %chars is share of tool_result bytes only --", c))
    print(f"{'tool':<28}{'calls':>7}{'chars':>12}{'base64':>12}{'est tok':>10}{'%chars':>9}{'mean':>9}{'p95':>9}")
    for t in report["tools"]:
        note = "  (mostly base64)" if t["base64_chars"] > t["chars"] * 0.5 > 0 else ""
        print(f"{t['name']:<28}{t['count']:>7,}{t['chars']:>12,}{t['base64_chars']:>12,}"
              f"{fmt_bytes_as_tokens(t['est_tokens']):>10}{t['pct_of_tool_result_chars']:>8.1f}%"
              f"{t['mean']:>9.0f}{t['p95']:>9.0f}{note}")

    print()
    print(color(bold, "-- top 10 most expensive single tool results (by raw chars, not tokens) --", c))
    for i, r in enumerate(report["top10"], 1):
        loc = os.path.basename(r["file"])
        if r["base64_chars"] > r["chars"] * 0.5:
            size_note = "(base64 image data - not converted to a token estimate)"
        else:
            size_note = f"(~{fmt_bytes_as_tokens(r['est_tokens'])} est tok)"
        print(f"{i:>2}. {color('33', r['tool'], c):<28} {r['chars']:>10,} chars {size_note}  "
              f"{r['preview']!r}  [{loc}]")

    if report["timeline"]:
        print()
        print(color(bold, "-- growth timeline (message index ->); NOT the same as live window size --", c))
        chars_curve = [t[1] for t in report["timeline"]]
        cache_curve = [t[2] for t in report["timeline"] if t[2] is not None]
        marks = [comp["msg_index"] for comp in report["compactions"]]
        print(color("36", "cumulative transcript chars: ", c) + sparkline(chars_curve, marks=marks))
        if cache_curve:
            print(color("35", "real cache_read_input_tokens: ", c) + sparkline(cache_curve, marks=marks))
        if marks:
            print(f"  {COMPACTION_MARK} = compaction boundary ({len(marks)} detected) - "
                  f"transcript volume before a mark was NOT all in the window after it")

    if report["usage_message_count"]:
        print()
        print(color(bold, "-- real usage totals (ground truth, from transcript 'usage' blocks) --", c))
        for k, v in report["usage_totals"].items():
            print(f"  {k}: {v:,.0f}")
        print(f"  (from {report['usage_message_count']:,} messages carrying a usage block; "
              f"cache_read_input_tokens repeats a large number every turn, see README Limitations)")


CATEGORY_COLORS = {
    "tool_result": "#4c8bf5",
    "thinking": "#9b6bd6",
    "assistant_text": "#3fae5b",
    "user_text": "#2aa8a0",
    "tool_use_input": "#e08b2d",
    "images_documents": "#d6558a",
}


def build_html(report, title):
    # Box area = raw chars (bytes), uniformly across every item. Tokens are
    # not used for sizing: a base64 screenshot and a text blob of the same
    # byte size would otherwise get wildly different, incomparable areas.
    items = []
    for t in report["tools"]:
        items.append({"name": t["name"], "cat": "tool_result", "value": t["chars"],
                      "chars": t["chars"], "base64_chars": t["base64_chars"],
                      "est_tokens": t["est_tokens"], "count": t["count"]})
    for cat in report["categories"]:
        if cat["category"] == "tool_result":
            continue
        items.append({"name": cat["category"], "cat": cat["category"], "value": cat["chars"],
                      "chars": cat["chars"], "base64_chars": cat["base64_chars"],
                      "est_tokens": cat["est_tokens"], "count": cat["count"]})
    items.sort(key=lambda i: -i["value"])
    total = sum(i["value"] for i in items) or 1

    data_json = json.dumps({"items": items, "total": total, "colors": CATEGORY_COLORS, "title": title})

    return HTML_TEMPLATE.replace("__DATA__", data_json).replace("__TITLE__", title)


HTML_TEMPLATE = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>ctxlens - __TITLE__</title>
<style>
  :root {
    --bg: #f6f7f9; --fg: #1b1e24; --muted: #6b7280; --border: #d7dbe0; --card: #ffffff;
  }
  @media (prefers-color-scheme: dark) {
    :root { --bg: #14161a; --fg: #e7e9ee; --muted: #9aa1ac; --border: #33373f; --card: #1c1f25; }
  }
  * { box-sizing: border-box; }
  body { margin: 0; padding: 24px; background: var(--bg); color: var(--fg);
         font: 14px/1.4 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
  h1 { font-size: 18px; margin: 0 0 4px; }
  p.sub { color: var(--muted); margin: 0 0 20px; }
  #tree { position: relative; width: 100%; height: 560px; border: 1px solid var(--border);
          border-radius: 8px; overflow: hidden; background: var(--card); }
  .box { position: absolute; border: 1px solid var(--bg); overflow: hidden; cursor: default;
         transition: filter 0.1s ease; }
  .box:hover { filter: brightness(1.15); z-index: 5; }
  .label { position: absolute; top: 3px; left: 5px; right: 5px; color: #fff; font-size: 11px;
           text-shadow: 0 1px 2px rgba(0,0,0,.6); pointer-events: none; white-space: nowrap;
           overflow: hidden; text-overflow: ellipsis; }
  #tip { position: fixed; display: none; background: var(--card); color: var(--fg);
         border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; font-size: 12px;
         pointer-events: none; box-shadow: 0 4px 16px rgba(0,0,0,.25); z-index: 10; max-width: 280px; }
  .legend { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 14px; font-size: 12px; color: var(--muted); }
  .swatch { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 5px; }
</style>
</head>
<body>
<h1>ctxlens - __TITLE__</h1>
<p class="sub">box area = attributed chars (bytes), not a token estimate. hover a box for both chars and estimated tokens.</p>
<div id="tree"></div>
<div class="legend" id="legend"></div>
<div id="tip"></div>
<script>
const DATA = __DATA__;

function layout(items, x, y, w, h, horizontal) {
  if (items.length === 0) return [];
  if (items.length === 1) return [Object.assign({}, items[0], {x, y, w, h})];
  let total = items.reduce((s, i) => s + i.value, 0);
  let acc = 0, splitIdx = 1;
  for (let i = 0; i < items.length; i++) {
    acc += items[i].value;
    if (acc >= total / 2) { splitIdx = i + 1; break; }
  }
  splitIdx = Math.min(Math.max(splitIdx, 1), items.length - 1);
  let left = items.slice(0, splitIdx), right = items.slice(splitIdx);
  let leftVal = left.reduce((s, i) => s + i.value, 0);
  let frac = leftVal / total;
  if (horizontal) {
    let w1 = w * frac;
    return [...layout(left, x, y, w1, h, false), ...layout(right, x + w1, y, w - w1, h, false)];
  } else {
    let h1 = h * frac;
    return [...layout(left, x, y, w, h1, true), ...layout(right, x, y + h1, w, h - h1, true)];
  }
}

const tree = document.getElementById('tree');
const tip = document.getElementById('tip');

// render() is re-run on load/resize rather than once at parse time: some
// embedding contexts report a near-zero #tree width on the very first
// synchronous layout pass (before final reflow), which would otherwise
// collapse every box to nothing.
function render() {
  tree.innerHTML = '';
  const rect = tree.getBoundingClientRect();
  if (rect.width < 10 || rect.height < 10) return;
  const boxes = layout(DATA.items, 0, 0, rect.width, rect.height, true);

  for (const b of boxes) {
    if (b.w < 1 || b.h < 1) continue;
    const el = document.createElement('div');
    el.className = 'box';
    el.style.left = b.x + 'px';
    el.style.top = b.y + 'px';
    el.style.width = b.w + 'px';
    el.style.height = b.h + 'px';
    el.style.background = DATA.colors[b.cat] || '#888';
    if (b.w > 40 && b.h > 16) {
      const label = document.createElement('div');
      label.className = 'label';
      label.textContent = b.name;
      el.appendChild(label);
    }
    const pct = (100 * b.value / DATA.total).toFixed(1);
    const base64Note = b.base64_chars > 0
      ? `<br><span style="opacity:.7">${b.base64_chars.toLocaleString()} chars are base64 - excluded from est tokens</span>`
      : '';
    el.addEventListener('mousemove', (e) => {
      tip.style.display = 'block';
      tip.style.left = (e.clientX + 14) + 'px';
      tip.style.top = (e.clientY + 14) + 'px';
      tip.innerHTML = `<b>${b.name}</b><br>${b.chars.toLocaleString()} chars (${pct}% of total bytes) &middot; `
        + `~${Math.round(b.est_tokens).toLocaleString()} est tokens (text-only)<br>${b.count.toLocaleString()} calls${base64Note}`;
    });
    el.addEventListener('mouseleave', () => { tip.style.display = 'none'; });
    tree.appendChild(el);
  }
}

let resizeTimer;
window.addEventListener('resize', () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(render, 100);
});
window.addEventListener('load', render);
render();
setTimeout(render, 50); // catch late reflows (fonts, initial paint) in odd embedding contexts

const legend = document.getElementById('legend');
for (const [cat, col] of Object.entries(DATA.colors)) {
  const s = document.createElement('span');
  s.innerHTML = `<span class="swatch" style="background:${col}"></span>${cat}`;
  legend.appendChild(s);
}
</script>
</body>
</html>
"""


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ctxlens", description="Flamegraph for your context window.")
    ap.add_argument("path", nargs="?", help="transcript .jsonl (default: most recently modified)")
    ap.add_argument("--all", action="store_true", help="aggregate across every transcript under ~/.claude/projects")
    ap.add_argument("--html", metavar="OUT", help="write a self-contained HTML treemap to OUT")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args(argv)

    stats = Stats()

    if args.all:
        files = find_all_transcripts()
        if not files:
            print(f"no transcripts found under {PROJECTS_DIR}", file=sys.stderr)
            return 1
        for i, path in enumerate(files):
            try:
                process_file(path, stats)
            except OSError:
                continue
            if not args.json and sys.stderr.isatty():
                print(f"\r  scanned {i+1}/{len(files)} files...", end="", file=sys.stderr)
        if not args.json and sys.stderr.isatty():
            print(file=sys.stderr)
        title = f"--all ({stats.n_files} transcripts under {PROJECTS_DIR})"
    else:
        path = args.path or find_latest_transcript()
        if not path or not os.path.exists(path):
            print("no transcript found (pass a path, or run without one to auto-pick the latest)", file=sys.stderr)
            return 1
        process_file(path, stats)
        title = path

    report = build_report(stats)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report, use_color=sys.stdout.isatty(), title=title, is_all=args.all)

    if args.html:
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(build_html(report, title))
        print(f"\nwrote treemap: {args.html}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
