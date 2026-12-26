"""F36: settings per provider in the configuration files."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from common.errors import CADError
from llm_gateway import Usage, build_provider, load_providers_config
from llm_gateway.config import ProvidersConfig
from llm_gateway.models import Price

ROOT = Path(__file__).resolve().parents[2]
FILES = ["model_providers.yaml", "model_providers.compose.yaml"]


def _load(tmp_path: Path, entry: dict) -> ProvidersConfig:
    file = tmp_path / "p.yaml"
    file.write_text(
        yaml.safe_dump({"default_provider": "x", "providers": {"x": entry}})
    )
    return load_providers_config(file)


@pytest.mark.parametrize("name", FILES)
def test_shipped_files_stay_local_and_every_cloud_entry_has_a_price(name):
    cfg = load_providers_config(ROOT / "configs" / name)
    assert cfg.default_provider == "ollama"
    assert cfg.privacy.allow_external_data_transfer is False
    for key, entry in cfg.providers.items():
        provider = build_provider(key, cfg, environ={})
        assert provider.info.provider_id == key
        if not provider.info.is_local and entry.kind != "ollama":
            assert entry.price is not None and entry.max_output_tokens, key
            assert entry.vision is False and entry.api_key_env, key


def test_both_files_differ_only_in_the_address_of_the_local_server():
    one, two = (
        load_providers_config(ROOT / "configs" / f).model_dump(mode="json")
        for f in FILES
    )
    for cfg in (one, two):
        cfg["providers"]["ollama"].pop("base_url")
    assert one == two


@pytest.mark.parametrize(
    "entry",
    [
        {"kind": "openai_compatible", "model": "m"},  # no address
        {"kind": "anthropic", "model": "m", "send_temperature": True},
        {"kind": "anthropic", "model": "m", "output_limit_field": "max_tokens"},
        {"kind": "anthropic", "model": "m", "structured_output": "json_object"},
        {"kind": "ollama", "model": "m", "effort": "low"},
        {"kind": "ollama", "model": "m", "vision": True},
        {"kind": "ollama", "model": "m", "api_key_env": "X"},
        {"kind": "openai", "model": "m", "max_output_tokens": 0},
        {"kind": "openai", "model": "m", "effort": "huge"},
        {"kind": "openai", "model": "m", "api_key": "sk-1"},
    ],
)
def test_settings_that_do_not_fit_are_refused(tmp_path, entry):
    with pytest.raises(CADError):
        _load(tmp_path, entry)


def test_a_compatible_server_can_be_configured(tmp_path):
    cfg = _load(
        tmp_path,
        {
            "kind": "openai_compatible",
            "model": "m",
            "base_url": "http://localhost:8000/v1",
        },
    )
    info = build_provider("x", cfg, environ={}).info
    assert info.is_local and info.provider_id == "x" and info.model_id == "m"


def test_cost_in_millionths_of_a_dollar():
    price = Price(input_usd_per_mtok=2, output_usd_per_mtok=10, as_of="2026-12-26")
    usage = Usage(prompt_tokens=1000, completion_tokens=250, calls=1)
    assert price.cost_microusd(usage) == 4500
    assert price.cost_microusd(Usage(prompt_tokens=1)) == 2
    cheap = Price(input_usd_per_mtok=0.1, output_usd_per_mtok=0.5, as_of="2026-12-26")
    assert cheap.cost_microusd(Usage(prompt_tokens=1)) == 1  # rounded up
