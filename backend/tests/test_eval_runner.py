from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from chat import chat_agent
from chat.evals import runner
from chat.evals.runner import (
    _below_pass_rate,
    _case_get,
    _pass_rate,
    _print_summary,
    _write_results,
    load_cases,
    main,
    run_case,
    run_eval,
    score_case as runner_score_case,
    select_cases,
)
from chat.evals.scorers import score_case
from chat.form_contracts import ChatReply, FormUpdates


def test_run_eval_retries_429(monkeypatch: pytest.MonkeyPatch) -> None:
    graph = MagicMock()
    graph.invoke.side_effect = [
        HTTPException(
            status_code=429,
            detail="The model provider is rate-limited. Wait a few seconds and try again.",
        ),
        {
            "reply": ChatReply(
                message="Noise is added error.",
                form_changes_intended=False,
                form_updates=None,
            ),
            "sources": [],
            "attempts": 1,
            "validation_errors": [],
            "raw_updates": None,
        },
    ]
    monkeypatch.setattr("chat.evals.runner.time.sleep", lambda _s: None)

    rows = run_eval(
        [
            {
                "id": "info-noise",
                "user_message": "what does noise mean?",
                "form_state": {},
                "history": [],
                "expect": {
                    "form_changes_intended": False,
                    "has_form_updates": False,
                    "search_called": False,
                },
                "tags": ["intent"],
            }
        ],
        graph=graph,
    )

    assert rows[0]["passed"] is True
    assert rows[0]["error"] is None
    assert graph.invoke.call_count == 2


def test_run_case_persists_validation_error_log() -> None:
    graph = MagicMock()
    graph.invoke.return_value = {
        "reply": ChatReply(
            message="Corrected names.",
            form_changes_intended=True,
            form_updates=None,
        ),
        "sources": [],
        "attempts": 2,
        "validation_errors": [],
        "validation_error_log": [
            "formulation_groups: ingredient 'TPO (photoinitiator)' uses parentheses as an annotation."
        ],
        "raw_updates": None,
    }
    result = run_case(
        graph,
        {
            "id": "setup-dlp",
            "user_message": "Set up a UV-curable DLP resin dataset.",
            "form_state": {},
            "history": [],
            "expect": {"form_changes_intended": True},
            "tags": ["setup"],
        },
    )
    assert result["validation_errors"] == [
        "formulation_groups: ingredient 'TPO (photoinitiator)' uses parentheses as an annotation."
    ]


def test_score_require_citations_accepts_title_brackets() -> None:
    case = {
        "id": "cite-photoinitiator-claims",
        "expect": {"require_citations": True, "citations_subset": True},
    }
    message = (
        "TPO is preferred for 405 nm【Eval source 1】. "
        "Irgacure 819 offers deep cure【Eval source 2】."
    )
    result = {
        "message": message,
        "reply": {"message": message},
        "cited_sources": [],
        "retrieved_sources": [
            {
                "title": "Eval source 1",
                "url": "https://example.com/eval/source-1",
            },
            {
                "title": "Eval source 2",
                "url": "https://example.com/eval/source-2",
            },
        ],
    }
    scores = score_case(case, result)
    assert scores["require_citations"] == 1.0
    assert scores["citations_subset"] == 1.0


def test_case_get_handles_dict_object_and_defaults() -> None:
    assert _case_get({"id": "a"}, "id") == "a"
    assert _case_get(SimpleNamespace(id="b", extra=None), "id") == "b"
    assert _case_get(SimpleNamespace(extra=None), "extra", "fallback") == "fallback"
    assert _case_get(SimpleNamespace(), "missing", "fallback") == "fallback"


def test_load_cases_uses_schema_loader_and_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jsonl = tmp_path / "cases.jsonl"
    jsonl.write_text('{"id": "c1"}\n\n{"id": "c2"}\n')

    monkeypatch.setattr(
        runner.schema, "load_golden_set", lambda p: [{"id": "from-schema"}]
    )
    assert load_cases(jsonl) == [{"id": "from-schema"}]

    monkeypatch.setattr(runner.schema, "load_golden_set", None)
    assert load_cases(jsonl) == [{"id": "c1"}, {"id": "c2"}]

    bad = tmp_path / "bad.jsonl"
    bad.write_text("{not json}\n")
    with pytest.raises(ValueError, match="invalid JSONL"):
        load_cases(bad)


def test_runner_score_case_returns_empty_when_scorer_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner.scorers, "score_case", None)
    assert runner_score_case({"id": "x"}, {}) == {}


def test_select_cases_filters_by_ids_and_tags() -> None:
    cases = [
        {"id": "c1", "tags": ["core", "intent"]},
        {"id": "c2", "tags": ["setup"]},
        {"id": "c3", "tags": ["core"]},
    ]
    assert [c["id"] for c in select_cases(cases, ids=["c1", "c3"])] == ["c1", "c3"]
    assert [c["id"] for c in select_cases(cases, tags=["core"])] == ["c1", "c3"]
    assert [
        c["id"] for c in select_cases(cases, ids=["c1", "c3"], tags=["intent"])
    ] == ["c1"]

    with pytest.raises(ValueError, match="unknown golden-set ids: missing"):
        select_cases(cases, ids=["missing"])


def test_run_case_handles_updates_search_and_errors() -> None:
    graph = MagicMock()

    def _invoke(_payload: dict) -> dict:
        sources = chat_agent.search_chemistry_sources(["resin photoinitiator"])
        return {
            "reply": ChatReply(
                message="Updated rows.",
                form_changes_intended=True,
                form_updates=FormUpdates(num_rows=120),
            ),
            "sources": sources,
            "attempts": 1,
            "validation_errors": [],
            "raw_updates": {"num_rows": 120},
        }

    graph.invoke.side_effect = _invoke
    result = run_case(
        graph,
        {
            "id": "edit-rows",
            "user_message": "Set rows to 120",
            "form_state": {"num_rows": 50},
            "history": [],
            "expect": {"form_changes_intended": True},
            "tags": ["edit"],
        },
    )
    assert result["search_called"] is True
    assert result["search_queries"] == ["resin photoinitiator"]
    assert result["applied_updates"] == {"num_rows": 120}

    failing_graph = MagicMock()
    failing_graph.invoke.side_effect = RuntimeError("boom")
    err_result = run_case(failing_graph, {"id": "err-case", "user_message": "hi"})
    assert err_result["error"] == "RuntimeError: boom"
    assert err_result["form_changes_intended"] is None


def test_run_eval_marks_error_as_failed() -> None:
    graph = MagicMock()
    graph.invoke.side_effect = RuntimeError("unexpected")
    rows = run_eval([{"id": "err-case", "user_message": "hi"}], graph=graph)
    assert rows[0]["passed"] is False
    assert rows[0]["scores"] == {}


def test_pass_rate_below_threshold_write_and_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [
        {
            "id": "p1",
            "error": None,
            "passed": True,
            "latency_s": 0.1,
            "scores": {"a": 1.0},
        },
        {
            "id": "f1",
            "error": None,
            "passed": False,
            "latency_s": 0.2,
            "scores": {"a": 0.0},
        },
        {
            "id": "e1",
            "error": "RuntimeError: x",
            "passed": False,
            "latency_s": 0.3,
            "scores": {},
        },
        {"id": "u1", "error": None, "passed": None, "latency_s": 0.4, "scores": {}},
    ]

    assert _pass_rate(rows) == (1, 4, 0.25)
    assert _pass_rate([]) == (0, 0, 0.0)
    assert _below_pass_rate(rows, 0.0) is False
    assert _below_pass_rate(rows, 0.5) is True
    assert _below_pass_rate(rows, 0.25) is False
    assert _below_pass_rate([], 0.5) is True

    out_file = tmp_path / "sub" / "results.json"
    _write_results(rows, out_file, tmp_path / "golden.jsonl")
    assert out_file.exists()

    _print_summary(rows)
    captured = capsys.readouterr().out
    assert "1/4 cases passed (25%)" in captured
    assert "RuntimeError: x" in captured

    _print_summary([rows[3]])
    unscored_out = capsys.readouterr().out
    assert "score_case is not defined" in unscored_out


def test_main_cli_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "load_app_env", lambda: None)

    with pytest.raises(SystemExit, match="between 0 and 1"):
        main(["--min-pass-rate", "1.5"])

    monkeypatch.setattr(runner, "chat_api_key_error", lambda: "missing key")
    with pytest.raises(SystemExit, match="missing key"):
        main([])

    monkeypatch.setattr(runner, "chat_api_key_error", lambda: None)
    monkeypatch.setattr(
        runner, "load_cases", lambda _p: [{"id": "c1", "tags": ["core"]}]
    )

    with pytest.raises(SystemExit, match="no golden-set cases matched"):
        main(["--tag", "nonexistent"])

    out_path = tmp_path / "out.json"
    monkeypatch.setattr(
        runner,
        "run_eval",
        lambda _cases: [
            {
                "id": "c1",
                "error": None,
                "passed": True,
                "latency_s": 0.1,
                "scores": {"s": 1.0},
            }
        ],
    )
    assert main(["--out", str(out_path), "--min-pass-rate", "0.5"]) == 0
    assert out_path.exists()

    monkeypatch.setattr(
        runner,
        "run_eval",
        lambda _cases: [
            {
                "id": "c1",
                "error": None,
                "passed": False,
                "latency_s": 0.1,
                "scores": {"s": 0.0},
            }
        ],
    )
    assert main(["--out", str(out_path), "--min-pass-rate", "0.5"]) == 1
