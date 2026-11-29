"""Calculs du rapport coût/latence (fonctions pures)."""
import json
import math

from eval.cost_latency import cost_per_1000, percentile, read_runs, split_tokens

PRICES = {"small": {"input": 1.0, "output": 2.0}, "big": {"input": 10.0, "output": 20.0}}


def test_percentile_interpolates_and_handles_empty():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([5], 95) == 5
    assert math.isnan(percentile([], 50))


def test_split_tokens_version_a_all_agent():
    meta = {"input_tokens": 1000, "output_tokens": 200}
    assert split_tokens("A", meta, (500, 100)) == {"extraction": (0.0, 0.0), "agent": (1000, 200)}


def test_split_tokens_version_b_never_negative():
    meta = {"input_tokens": 300, "output_tokens": 50}
    s = split_tokens("B", meta, (500, 100))  # l'estimation dépasse le total : plafonnée
    assert s["agent"] == (0, 0) and s["extraction"] == (300, 50)


def test_cost_per_1000():
    tokens = {"extraction": (1_000, 0), "agent": (0, 1_000)}
    # 1000 req x (1000 tok x $1/M + 1000 tok x $20/M) = 1 + 20
    assert cost_per_1000(tokens, ("small", "big"), PRICES) == 21.0


def test_read_runs_skips_errors_and_partial_lines(tmp_path):
    p = tmp_path / "r.jsonl"
    p.write_text(
        json.dumps({"query_id": "q1", "error": None, "response": {"x": 1}}) + "\n"
        + json.dumps({"query_id": "q2", "error": "boom", "response": None}) + "\n"
        + '{"query_id": "q3", "resp',  # ligne coupée
        encoding="utf-8",
    )
    assert list(read_runs(p)) == ["q1"]
