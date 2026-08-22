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

**The headline number**, measured on a real 3,933-message session
(`31b6ec59-3405-458c-8181-b213fc881610.jsonl`):

> Tool results were **69.6%** of that session's estimated context. The top 3
> Bash calls alone cost **~11,049 estimated tokens** (44,195 chars) — and a
> single browser screenshot tool result cost 5x that on its own (227,630
> chars, ~56.9k estimated tokens).

Full output of `python3 -m ctxlens 31b6ec59-3405-458c-8181-b213fc881610.jsonl`:

```
=== ctxlens: 31b6ec59-3405-458c-8181-b213fc881610.jsonl ===
messages: 3933   files: 1
estimated total context bytes attributed: 19,425,018 chars (~4.86M tokens, len/4 estimate)

-- by category (estimated) --
category                   chars  est tokens       %   count
tool_result           13,528,964       3.38M   69.6%   1,218
images_documents       4,733,280       1.18M   24.4%      16
tool_use_input           680,925      170.2k    3.5%   1,218
user_text               263,832       66.0k    1.4%     212
assistant_text           218,017       54.5k    1.1%     612
thinking                       0           0    0.0%     663  (text not stored in transcript)

-- by tool (tool_result content only), sorted by cost --
tool                          calls       chars   est tok % tool out     mean      p95
mcp__claude-in-chrome__computer    284  12,526,635     3.13M      92.6%    44108   145209
Bash                            462     475,386    118.8k       3.5%     1029     4735
Read                             37     121,076     30.3k       0.9%     3272    10316
mcp__web-reader__webReader        9      92,066     23.0k       0.7%    10230    18227
mcp__claude-in-chrome__get_page_text     24      78,894     19.7k       0.6%     3287     6649
mcp__web-search-prime__web_search_prime     25      69,266     17.3k       0.5%     2771     3199
ExitPlanMode                      2      19,465      4.9k       0.1%     9732    10727
Agent                            18      17,993      4.5k       0.1%     1000     1050
... (39 tools total, run it yourself to see all of them)

-- top 10 most expensive single tool results --
 1. mcp__claude-in-chrome__computer    227,630 chars (~56.9k tok)  '{"action": "screenshot", "tabId": 2139057419}'
 2. mcp__claude-in-chrome__computer    173,237 chars (~43.3k tok)  '{"action": "screenshot", "tabId": 2139057505}'
 3. mcp__claude-in-chrome__computer    172,381 chars (~43.1k tok)  '{"action": "screenshot", "tabId": 2139057505}'
 4. mcp__claude-in-chrome__computer    167,614 chars (~41.9k tok)  '{"action": "scroll", "coordinate": [750, 400], "scroll_direction": "down", "scroll_amount": 10, "tab'
 5. mcp__claude-in-chrome__computer    167,221 chars (~41.8k tok)  '{"action": "screenshot", "tabId": 2139057505}'
 6. mcp__claude-in-chrome__computer    162,111 chars (~40.5k tok)  '{"action": "screenshot", "tabId": 2139057419}'
 7. mcp__claude-in-chrome__computer    161,765 chars (~40.4k tok)  '{"action": "screenshot", "tabId": 2139057505}'
 8. mcp__claude-in-chrome__computer    159,701 chars (~39.9k tok)  '{"action": "scroll", "coordinate": [750, 400], "scroll_direction": "down", "scroll_amount": 10, "tab'
 9. mcp__claude-in-chrome__computer    158,857 chars (~39.7k tok)  '{"action": "scroll", "coordinate": [750, 400], "scroll_direction": "down", "scroll_amount": 10, "tab'
10. mcp__claude-in-chrome__computer    156,993 chars (~39.2k tok)  '{"action": "zoom", "tabId": 2139058520, "region": [620, 130, 920, 290]}'

-- context growth timeline (message index ->) --
cumulative estimated tokens:      ▁▁▁▁▂▃▃▃▃▄▄▄▄▄▄▄▄▄▄▄▄▄▄▅▅▅▅▅▅▅▅▅▅▅▅▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇█
real cache_read_input_tokens:    ▁▁▁▂▂▂▃▃▃▃▄▄▄▅▅▅▅▆▆▆▇▆▆▆▆▇ ▁▁▂▂▂▃▃▄▄▄▄▅▅▅▅▆▆▆▆▇▇▇█ ▁▁▁▂▂▂

-- real usage totals (ground truth, from transcript 'usage' blocks) --
  input_tokens: 4,984
  output_tokens: 1,702,054
  cache_creation_input_tokens: 8,470,652
  cache_read_input_tokens: 1,211,037,942
  (from 2,493 messages carrying a usage block)
```

Note the story this session actually tells: it's not the 462 Bash calls that
hurt — it's 284 browser screenshots at ~44k chars each. The per-tool table
makes that visible; a raw transcript doesn't.

### `--all`, across everything

Aggregated over every transcript on this machine — **2,054 files, 194,371
messages** — streamed line-by-line (never loading a whole file into memory):

```
=== ctxlens: --all (2054 transcripts under /Users/parthsingh/.claude/projects) ===
messages: 194371   files: 2054
estimated total context bytes attributed: 485,651,088 chars (~121.41M tokens, len/4 estimate)

-- by category (estimated) --
category                   chars  est tokens       %   count
tool_result          330,753,315      82.69M   68.1%  62,483
tool_use_input        56,437,951      14.11M   11.6%  62,490
user_text             36,044,545       9.01M    7.4%   8,180
images_documents      31,946,980       7.99M    6.6%     115
assistant_text        19,482,132       4.87M    4.0%  24,786
thinking              10,986,165       2.75M    2.3%  36,442

-- by tool (tool_result content only), sorted by cost, top 10 of 130+ --
tool                          calls       chars   est tok % tool out     mean      p95
Read                         10,564 189,423,122    47.36M      57.3%    17931    42545
mcp__claude-in-chrome__computer  1,871  68,018,399    17.00M      20.6%    36354   135369
Bash                         33,273  51,631,494    12.91M      15.6%     1552     6799
mcp__Claude_Browser__computer    148   5,312,470     1.33M       1.6%    35895    91027
mcp__claude-in-chrome__browser_batch     65   3,538,227    884.6k       1.1%    54434   148601
mcp__gbrain__search             206   1,753,769    438.4k       0.5%     8513    40214
Agent                         1,343   1,632,308    408.1k       0.5%     1215     1075
ExitPlanMode                     99   1,209,682    302.4k       0.4%    12219    26109
Edit                          5,983   1,195,030    298.8k       0.4%      200      238
WebSearch                       382   1,139,974    285.0k       0.3%     2984     3604

-- real usage totals (ground truth, from transcript 'usage' blocks) --
  input_tokens: 19,528,111
  output_tokens: 108,510,487
  cache_creation_input_tokens: 1,160,440,600
  cache_read_input_tokens: 27,848,806,675
  (from 123,732 messages carrying a usage block)
```

Lifetime leaderboard: **Read** has cost more attributed context than any
other tool across this whole machine's history (189M chars, 57.3% of all
tool output ever produced), with the browser-automation tools (screenshots)
a distant second.

## How it works

Each line of a transcript is one JSON object; `message.content` is a list of
blocks (`text`, `thinking`, `tool_use`, `tool_result`, `image`, `document`).
ctxlens streams every file line-by-line, keeps a `tool_use.id -> tool name`
map so it can attribute a later `tool_result` back to the tool that produced
it, and buckets every block's size into a category. A bounded 10-item heap
tracks the biggest individual tool results as it goes, so it never has to
hold the whole file (or all files, for `--all`) in memory at once.

## Limitations

- **The `/4` estimate is approximate.** Tokenization depends on the actual
  BPE vocabulary and varies by content (code, prose, JSON, base64 all tokenize
  differently) — `chars/4` is a widely-used rule of thumb, not a real
  tokenizer. Treat "estimated tokens" as directional, not exact.
- **Real `usage` numbers are reported separately, and are not comparable to
  the estimate.** They come straight from the API's `usage` block on each
  assistant turn and are ground truth for that turn — but summing them across
  a whole session (as the "real usage totals" section does) is **not** the
  same as "total tokens in the session": `cache_read_input_tokens` in
  particular is roughly the size of the cached context re-read on *every*
  turn, so it repeats a large, growing number over and over and the sum
  balloons past any sane context-window size (see the 27.8B lifetime total
  above). Use the per-message timeline curve, not the summed total, to reason
  about actual context size at a point in time.
- **Reasoning ("thinking") tokens are invisible to any transcript-based
  analysis.** Claude Code persists only the `signature` field for a thinking
  block and strips the actual reasoning text before writing the transcript to
  disk — so ctxlens correctly reports 0 chars for those blocks even though the
  count is nonzero, and real context use was higher than any tool reading
  these files can attribute.
- **Image/document blocks are sized by their base64 payload**, not by real
  image tokens (which the API computes from pixel dimensions) — this is a
  proxy for "bytes transferred," not "tokens billed."
- **Malformed or truncated lines are skipped silently.** With 2,000+ files
  some lines don't parse; ctxlens just moves on rather than crashing a whole
  scan over one bad line.
- No dependencies were added to make any of this more precise — see
  `pyproject.toml`.

---

Part of a five-tool agent-ops suite: [ctxlens](https://github.com/Ps23102004/ctxlens) · [squeeze](https://github.com/Ps23102004/squeeze) · [agentvcr](https://github.com/Ps23102004/agentvcr) · [memgc](https://github.com/Ps23102004/memgc) · [membench](https://github.com/Ps23102004/membench)
