"""Plain-assert tests for ctxlens. Run: python3 test_ctxlens.py
Builds a tiny synthetic transcript in a temp dir - never touches real ~/.claude data."""
import json
import os
import tempfile

from ctxlens import Stats, build_report, process_file

LINES = [
    # 1. normal user text message
    {"type": "user", "message": {"role": "user", "content": "hello there"}},
    # 2. assistant message with text + thinking + a tool_use
    {"type": "assistant", "message": {"role": "assistant", "model": "claude-sonnet-5", "content": [
        {"type": "thinking", "thinking": "let me think"},         # 12 chars
        {"type": "text", "text": "ok doing it"},                  # 11 chars
        {"type": "tool_use", "id": "tu_1", "name": "Bash", "input": {"command": "ls -la"}},
    ], "usage": {"input_tokens": 100, "output_tokens": 20, "cache_creation_input_tokens": 5,
                 "cache_read_input_tokens": 50}}},
    # 3. tool_result as a plain string
    {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "tu_1", "content": "abcdefghij"},  # 10 chars
    ]}},
    # compaction boundary - has no "message" key, must not be counted as a message,
    # and must be recorded with the message count seen so far (3)
    {"type": "system", "subtype": "compact_boundary", "compactMetadata": {
        "preTokens": 1000, "postTokens": 100, "cumulativeDroppedTokens": 900}},
    # 4. another tool_use, then a tool_result whose content is a LIST of blocks (not a string)
    {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "tu_2", "name": "Read", "input": {"file_path": "/x.txt"}},
    ], "usage": {"input_tokens": 5, "output_tokens": 5, "cache_creation_input_tokens": 0,
                 "cache_read_input_tokens": 55}}},
    {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "tu_2", "content": [
            {"type": "text", "text": "0123456789012345678901234"},  # 25 chars
            {"type": "image", "source": {"type": "base64", "data": "AAAA"}},  # 4 chars
        ]},
    ]}},
    # malformed line - must be skipped without blowing up the whole run
    "{not valid json,,,",
]


def make_transcript(tmpdir):
    path = os.path.join(tmpdir, "fake_session.jsonl")
    with open(path, "w") as f:
        for line in LINES:
            f.write(line if isinstance(line, str) else json.dumps(line))
            f.write("\n")
    return path


def test_attribution_math():
    with tempfile.TemporaryDirectory() as tmp:
        path = make_transcript(tmp)
        stats = Stats()
        process_file(path, stats)
        report = build_report(stats)

        # malformed line skipped, everything else counted: 5 good lines
        assert stats.n_messages == 5, stats.n_messages

        cat = {c["category"]: c for c in report["categories"]}
        assert cat["thinking"]["chars"] == len("let me think")
        assert cat["assistant_text"]["chars"] == len("ok doing it")
        assert cat["user_text"]["chars"] == len("hello there")
        assert cat["tool_use_input"]["chars"] == len(json.dumps({"command": "ls -la"})) + \
            len(json.dumps({"file_path": "/x.txt"}))
        # tool_result: "abcdefghij" (10, str content) + 25 (text sub-block) + 4 (image data) = 39
        assert cat["tool_result"]["chars"] == 39, cat["tool_result"]["chars"]
        assert cat["tool_result"]["count"] == 2
        # the 4-char image block is base64 and must be excluded from the token estimate
        assert cat["tool_result"]["base64_chars"] == 4
        assert cat["tool_result"]["est_tokens"] == (39 - 4) / 4

        tools = {t["name"]: t for t in report["tools"]}
        assert tools["Bash"]["chars"] == 10
        assert tools["Bash"]["count"] == 1
        assert tools["Bash"]["base64_chars"] == 0
        assert tools["Bash"]["est_tokens"] == 10 / 4
        assert tools["Read"]["chars"] == 29  # 25 text + 4 image, attributed to Read since tu_2 -> Read
        assert tools["Read"]["count"] == 1
        assert tools["Read"]["base64_chars"] == 4
        assert tools["Read"]["est_tokens"] == (29 - 4) / 4  # image chars excluded from the estimate

        # est tokens overall excludes the 4 base64 chars too - never conflate the two
        assert report["total_base64_chars"] == 4
        assert report["total_est_tokens"] == (report["total_chars"] - 4) / 4

        # compaction boundary detected: recorded with the message count seen so far (3),
        # and does NOT itself count as a message
        assert report["compactions"] == [
            {"msg_index": 3, "pre_tokens": 1000, "post_tokens": 100, "dropped_tokens": 900}
        ], report["compactions"]

        # ground-truth usage totals summed separately from the estimate
        assert report["usage_totals"]["input_tokens"] == 105
        assert report["usage_totals"]["output_tokens"] == 25
        assert report["usage_totals"]["cache_read_input_tokens"] == 105
        assert report["usage_message_count"] == 2

        # top10 has our two tool_results, biggest first
        assert report["top10"][0]["chars"] == 29
        assert report["top10"][0]["tool"] == "Read"
        assert report["top10"][1]["chars"] == 10
        assert report["top10"][1]["tool"] == "Bash"
        assert "ls -la" in report["top10"][1]["preview"]

    print("test_attribution_math: OK")


def test_malformed_and_empty_lines_are_skipped():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "junk.jsonl")
        with open(path, "w") as f:
            f.write("\n")  # blank
            f.write("not json at all\n")
            f.write(json.dumps({"type": "queue-operation", "foo": "bar"}) + "\n")  # no "message" key
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}}) + "\n")
        stats = Stats()
        process_file(path, stats)
        assert stats.n_messages == 1, stats.n_messages
        assert stats.category_chars["user_text"] == 2
    print("test_malformed_and_empty_lines_are_skipped: OK")


def test_multiple_files_accumulate_into_one_stats():
    with tempfile.TemporaryDirectory() as tmp:
        p1 = make_transcript(tmp)
        p2 = os.path.join(tmp, "second.jsonl")
        with open(p2, "w") as f:
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "abc"}}) + "\n")
        stats = Stats()
        process_file(p1, stats)
        process_file(p2, stats)
        assert stats.n_files == 2
        assert stats.n_messages == 6
        report = build_report(stats)
        cat = {c["category"]: c for c in report["categories"]}
        assert cat["user_text"]["chars"] == len("hello there") + len("abc")
    print("test_multiple_files_accumulate_into_one_stats: OK")


if __name__ == "__main__":
    test_attribution_math()
    test_malformed_and_empty_lines_are_skipped()
    test_multiple_files_accumulate_into_one_stats()
    print("ALL TESTS PASSED")
