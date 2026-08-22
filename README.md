# ctxlens

Flamegraph for your context window.

## The problem

Claude Code sessions hit compaction and nobody knows why. The transcript that
caused it is sitting right there in `~/.claude/projects/**/*.jsonl`, but
nothing reads it back to you in a way that says "this Bash call" or "this
screenshot" is what filled the window. ctxlens reads the real transcript and
attributes every byte to a tool, a category, and (where the file has it) a
ground-truth token count, so the next question isn't "why did I compact" but
"which of these five calls do I stop making."

## Install

Needs only Python 3.9+ (stdlib only, no dependencies).

```bash
git clone <this repo>
cd ctxlens
```

## Use

```bash
python3 -m ctxlens                       # analyze the most recently modified transcript
python3 -m ctxlens path/to/session.jsonl  # analyze one specific transcript
python3 -m ctxlens --all                  # aggregate across every transcript you have
python3 -m ctxlens --html out.html        # write a self-contained treemap
python3 -m ctxlens --json                 # machine-readable output
```

## What it found

**The headline number** is from `--all`, aggregated across every real
transcript on this machine (2,059 files, 197,265 messages, scanned
line-by-line in ~4 seconds):

> Of **488,239,142 attributed chars** ever written across every transcript
> this machine has, **68.0%** is `tool_result` content, and **229,704,544
> chars (47.1%)** of the whole pile is base64 payload (images and
> screenshots) — not prose, and excluded from every "estimated tokens"
> figure below. `Read` is the single biggest tool by `tool_result` bytes
> (57.2% of all tool_result chars) — but 64.3% of Read's own bytes turn
> out to be base64 too. `Bash`, which is pure text, cost **13.10M
> estimated tokens** across 33,859 calls.

That's a general, whole-history claim. For a concrete illustration of what
one session looks like, here's a single 3,933-message session
(`31b6ec59-3405-458c-8181-b213fc881610.jsonl`) — **illustrative of that one
session, not a general claim**:

> `tool_result` was 69.6% of that session's attributed transcript chars. The
> top 3 Bash tool_result calls alone cost ~11,049 estimated tokens (44,195
> chars, all text — Bash never carries base64). A single browser screenshot
> tool result, by contrast, was 227,630 chars of base64 image data — real
> bytes, but not converted into a token estimate, since base64 doesn't
> tokenize anything like prose.

Full output of `python3 -m ctxlens 31b6ec59-3405-458c-8181-b213fc881610.jsonl`:

```
=== ctxlens: 31b6ec59-3405-458c-8181-b213fc881610.jsonl ===
messages: 3933   files: 1
(single-session view - illustrative of ONE session, not a general claim; use --all for that)
transcript volume: 19,425,018 chars attributed across 2 compaction(s) -- NOT a live context-window size, see below and README Limitations
  of which 17,075,556 chars are base64 payload (images/screenshots), excluded from the token estimate below
  text-like chars: ~587.4k estimated tokens (text/4)

-- by category: % is share of transcript chars (bytes), not tokens --
category                   chars      base64  est tokens  %chars   count
tool_result           13,528,964  12,342,276      296.7k   69.6%   1,218
images_documents       4,733,280   4,733,280           0   24.4%      16  (100% base64 - not a token estimate)
tool_use_input           680,925           0      170.2k    3.5%   1,218
user_text                263,832           0       66.0k    1.4%     212
assistant_text           218,017           0       54.5k    1.1%     612
thinking                       0           0           0    0.0%     663  (text not stored in transcript)

-- by tool (tool_result content only); %chars is share of tool_result bytes only --
tool                          calls       chars      base64   est tok   %chars     mean      p95
mcp__claude-in-chrome__computer    284  12,526,635  12,342,276     46.1k    92.6%    44108   145209  (mostly base64)
Bash                            462     475,386           0    118.8k     3.5%     1029     4735
Read                             37     121,076           0     30.3k     0.9%     3272    10316
mcp__web-reader__webReader        9      92,066           0     23.0k     0.7%    10230    18227
mcp__claude-in-chrome__get_page_text     24      78,894           0     19.7k     0.6%     3287     6649
mcp__web-search-prime__web_search_prime     25      69,266           0     17.3k     0.5%     2771     3199
ExitPlanMode                      2      19,465           0      4.9k     0.1%     9732    10727
Agent                            18      17,993           0      4.5k     0.1%     1000     1050
... (39 tools total, run it yourself to see all of them)

-- top 10 most expensive single tool results (by raw chars, not tokens) --
 1. mcp__claude-in-chrome__computer    227,630 chars (base64 image data - not converted to a token estimate)  '{"action": "screenshot", "tabId": 2139057419}'
 2. mcp__claude-in-chrome__computer    173,237 chars (base64 image data - not converted to a token estimate)  '{"action": "screenshot", "tabId": 2139057505}'
 3. mcp__claude-in-chrome__computer    172,381 chars (base64 image data - not converted to a token estimate)  '{"action": "screenshot", "tabId": 2139057505}'
 4. mcp__claude-in-chrome__computer    167,614 chars (base64 image data - not converted to a token estimate)  '{"action": "scroll", "coordinate": [750, 400], "scroll_direction": "down", "scroll_amount": 10, "tab'
 5. mcp__claude-in-chrome__computer    167,221 chars (base64 image data - not converted to a token estimate)  '{"action": "screenshot", "tabId": 2139057505}'
 6. mcp__claude-in-chrome__computer    162,111 chars (base64 image data - not converted to a token estimate)  '{"action": "screenshot", "tabId": 2139057419}'
 7. mcp__claude-in-chrome__computer    161,765 chars (base64 image data - not converted to a token estimate)  '{"action": "screenshot", "tabId": 2139057505}'
 8. mcp__claude-in-chrome__computer    159,701 chars (base64 image data - not converted to a token estimate)  '{"action": "scroll", "coordinate": [750, 400], "scroll_direction": "down", "scroll_amount": 10, "tab'
 9. mcp__claude-in-chrome__computer    158,857 chars (base64 image data - not converted to a token estimate)  '{"action": "scroll", "coordinate": [750, 400], "scroll_direction": "down", "scroll_amount": 10, "tab'
10. mcp__claude-in-chrome__computer    156,993 chars (base64 image data - not converted to a token estimate)  '{"action": "zoom", "tabId": 2139058520, "region": [620, 130, 920, 290]}'

-- growth timeline (message index ->); NOT the same as live window size --
cumulative transcript chars:      ▁▁▁▁▂▃▃▃▃▄▄▄▄▄▄▄▄▄▄▄▄▄▄✕▅▅▅▅▅▅▅▅▅▅▅▇▇▇▇▇▇▇▇▇▇▇▇✕▇▇▇▇▇▇█
real cache_read_input_tokens:    ▁▁▁▂▂▂▃▃▃▃▄▄▄▅▅▅▅▆▆▆▇▆▆▆▆▇ ▁▁▂▂▂▃▃▄▄▄▄▅▅▅✕▆▆▆▆▇▇▇█ ▁▁▁▂▂▂
  ✕ = compaction boundary (2 detected) - transcript volume before a mark was NOT all in the window after it

-- real usage totals (ground truth, from transcript 'usage' blocks) --
  input_tokens: 4,984
  output_tokens: 1,702,054
  cache_creation_input_tokens: 8,470,652
  cache_read_input_tokens: 1,211,037,942
  (from 2,493 messages carrying a usage block; cache_read_input_tokens repeats a large number every turn, see README Limitations)
```

Note the story this session actually tells: it's not the 462 Bash calls that
hurt — it's 284 browser screenshots. Almost all of their 12.5M chars is
base64 image data (not tokens in the prose sense), but it's still 12.5M real
bytes moving through the transcript, dwarfing everything else the session
did. The per-tool table, with its `base64` column, makes that visible; a raw
transcript doesn't.

### `--all`, across everything

Full output of `python3 -m ctxlens --all` (top 10 tools of 130+ shown; two
compaction-marked timeline rows omitted here for length, real output has
them):

```
=== ctxlens: --all (2059 transcripts under /Users/parthsingh/.claude/projects) ===
messages: 197265   files: 2059
transcript volume: 488,239,142 chars attributed across 4 compaction(s) -- NOT a live context-window size, see below and README Limitations
  of which 229,704,544 chars are base64 payload (images/screenshots), excluded from the token estimate below
  text-like chars: ~64.63M estimated tokens (text/4)

-- by category: % is share of transcript chars (bytes), not tokens --
category                   chars      base64  est tokens  %chars   count
tool_result          332,036,806 197,757,564      33.57M   68.0%  63,452
tool_use_input        57,464,421           0      14.37M   11.8%  63,458
user_text             36,197,078           0       9.05M    7.4%   8,230
images_documents      31,946,980  31,946,980           0    6.5%     115  (100% base64 - not a token estimate)
assistant_text        19,607,692           0       4.90M    4.0%  25,115
thinking              10,986,165           0       2.75M    2.3%  37,020

-- by tool (tool_result content only); %chars is share of tool_result bytes only, top 10 of 130+ --
tool                          calls       chars      base64   est tok   %chars     mean      p95
Read                         10,645 189,809,844 122,121,512    16.92M    57.2%    17831    42545  (mostly base64)
mcp__claude-in-chrome__computer  1,871  68,018,399  66,917,284    275.3k    20.5%    36354   135369  (mostly base64)
Bash                         33,859  52,382,907           0    13.10M    15.8%     1547     6778
mcp__Claude_Browser__computer    153   5,401,726   5,376,900      6.2k     1.6%    35305    91027  (mostly base64)
mcp__claude-in-chrome__browser_batch     65   3,538,227   3,341,868     49.1k     1.1%    54434   148601  (mostly base64)
mcp__gbrain__search             206   1,753,769           0    438.4k     0.5%     8513    40214
Agent                         1,348   1,637,583           0    409.4k     0.5%     1215     1075
Edit                          6,132   1,218,832           0    304.7k     0.4%      199      238
ExitPlanMode                     99   1,209,682           0    302.4k     0.4%    12219    26109
WebSearch                       382   1,139,974           0    285.0k     0.3%     2984     3604

-- real usage totals (ground truth, from transcript 'usage' blocks) --
  input_tokens: 19,531,861
  output_tokens: 109,718,181
  cache_creation_input_tokens: 1,172,919,997
  cache_read_input_tokens: 28,255,804,332
  (from 125,607 messages carrying a usage block; cache_read_input_tokens repeats a large number every turn, see README Limitations)
```

Lifetime finding: **Read** has moved more attributed transcript bytes than
any other tool across this whole machine's history — but most of that
(122M of 190M chars, 64.3%) is base64, not prose, meaning Read's actual
*text*-token cost (16.92M est.) is smaller than Bash's (13.10M est. — over
2x more calls). Read the byte totals as "which tool moves the most data,"
and the est-tokens column as "which tool actually cost prose/JSON tokens" —
they answer different questions.

## How it works

Each line of a transcript is one JSON object; `message.content` is a list of
blocks (`text`, `thinking`, `tool_use`, `tool_result`, `image`, `document`).
ctxlens streams every file line-by-line, keeps a `tool_use.id -> tool name`
map so it can attribute a later `tool_result` back to the tool that produced
it, and buckets every block's size into a category. Image/document blocks
(wherever they appear, including nested inside a `tool_result` list) are
sized by their base64 payload and tracked *separately* from text-like chars,
so a token estimate is never computed over base64 data. A bounded 10-item
heap tracks the biggest individual tool results as it goes, and a
`compact_boundary` system event (which Claude Code writes into the
transcript at every compaction) is detected and recorded, so the report can
flag that its "transcript volume" total spans more than one context window.
None of this holds a whole file (or all files, for `--all`) in memory at
once.

## Limitations

- **"Transcript volume" is not "context window size."** The chars/tokens
  ctxlens sums are a running total across the *entire on-disk transcript*,
  including everything before every compaction. A session that compacted
  four times never held all of that volume in one window at once — the
  per-message `timeline` (with compaction boundaries marked `✕`) is the
  right way to reason about actual window occupancy at a point in time;
  the single "transcript volume" headline number is not.
- **Two percentages in this report have different denominators, and are
  labeled accordingly.** The category table's `%chars` is a share of all
  attributed transcript chars; the tool table's `%chars` is a share of
  `tool_result` chars only. Both are internally correct; they are not
  comparable to each other, and the report labels each with its own
  denominator rather than a bare `%`.
- **Base64 payloads (images, screenshots, some `document` blocks) are
  reported in chars only and excluded from every token estimate**, with a
  documented reason: the API tokenizes images from pixel dimensions, not
  character count, so `chars/4` on a base64 blob would be fabricating a
  number with no relationship to real image tokens. This matters more than
  it looks: in the numbers above, most of `Read`'s and the browser tools'
  `tool_result` bytes turn out to be base64, not prose.
- **The `/4` estimate applied to genuine text is still approximate.**
  Tokenization depends on the actual BPE vocabulary and varies by content
  (code, prose, JSON all tokenize differently) — `chars/4` is a widely-used
  rule of thumb, not a real tokenizer. Treat "estimated tokens" as
  directional, not exact.
- **Reasoning ("thinking") tokens are invisible to any transcript-based
  analysis.** Claude Code persists only the `signature` field for a thinking
  block and strips the actual reasoning text before writing the transcript to
  disk — so ctxlens correctly reports 0 chars for those blocks even though the
  count is nonzero, and real context use was higher than any tool reading
  these files can attribute.
- **Real `usage` numbers are reported separately, and are not comparable to
  the estimate.** They come straight from the API's `usage` block on each
  assistant turn and are ground truth for that turn — but summing them across
  a whole session (as the "real usage totals" section does) is **not** the
  same as "total tokens in the session": `cache_read_input_tokens` in
  particular is roughly the size of the cached context re-read on *every*
  turn, so it repeats a large, growing number over and over and the sum
  balloons past any sane context-window size (see the 28.3B lifetime total
  above). Use the per-message timeline curve, not the summed total, to reason
  about actual context size at a point in time.
- **Compaction detection relies on the `compact_boundary` system event**
  Claude Code writes into the transcript at each compaction. Detection is
  reliable when that marker is present; ctxlens makes no claim about
  transcript formats or Claude Code versions that might not emit it.
- **Malformed or truncated lines are skipped silently.** With 2,000+ files
  some lines don't parse; ctxlens just moves on rather than crashing a whole
  scan over one bad line.
- No dependencies were added to make any of this more precise — see
  `pyproject.toml`.

---

Part of a five-tool agent-ops suite: [ctxlens](https://github.com/Ps23102004/ctxlens) · [squeeze](https://github.com/Ps23102004/squeeze) · [agentvcr](https://github.com/Ps23102004/agentvcr) · [memgc](https://github.com/Ps23102004/memgc) · [membench](https://github.com/Ps23102004/membench)
