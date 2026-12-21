"""Połączenia z makiety korzystają z właściwego endpointu i klucza."""

from unittest.mock import patch

from automat.konfiguracja import modele_plik  # noqa: F401 — ścieżka vps
import model_zgodny


def test_openai_wysyla_prompt_z_kluczem_api():
    with patch.object(model_zgodny, "_json", return_value={
        "choices": [{"finish_reason": "stop", "message": {"content": "OK"}}],
    }) as http:
        assert model_zgodny.pytanie("openai", "klucz", "gpt-4.1", "System", "Prompt", 1, 5, "test") == "OK"
        dostawca, klucz, zasob, _, cialo = http.call_args.args
        assert (dostawca, klucz, zasob) == ("openai", "klucz", "chat/completions")
        assert cialo["model"] == "gpt-4.1"


def test_ollama_wybiera_model_z_lokalnego_katalogu():
    with patch.object(model_zgodny, "_json", side_effect=[
        {"data": [{"id": "qwen3:8b"}]},
        {"choices": [{"finish_reason": "stop", "message": {"content": "OK"}}]},
    ]) as http:
        assert model_zgodny.pytanie("ollama", "", "default", "", "Prompt", 1, 5, "test") == "OK"
        assert http.call_args.args[-1]["model"] == "qwen3:8b"
        assert all(w.args[1] == "" for w in http.call_args_list)
