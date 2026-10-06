"""Model auto-resolution: the requested model wins only if actually pulled."""
from antennaai.agent.brain import pick_model


def test_requested_model_wins_when_installed():
    model, note = pick_model(["a:1", "qwen3:8b"], "qwen3:8b")
    assert model == "qwen3:8b" and note == ""


def test_missing_requested_model_is_substituted_with_note():
    installed = ["nomic-embed-text:latest", "qwen3-coder:30b", "llama3:8b"]
    model, note = pick_model(installed, "qwen3:8b")
    assert model == "qwen3-coder:30b"
    assert "qwen3:8b is not pulled" in note


def test_embedding_models_are_never_picked():
    model, _ = pick_model(["nomic-embed-text:latest", "qwen3.8:27b"])
    assert model == "qwen3.8:27b"


def test_no_models_returns_requested_unchanged():
    model, note = pick_model([], "qwen3:8b")
    assert model == "qwen3:8b" and note == ""


def test_any_model_beats_none():
    model, note = pick_model(["weird-model"], "qwen3:8b")
    assert model == "weird-model" and note
