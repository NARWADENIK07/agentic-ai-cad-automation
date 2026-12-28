"""Release files stay in step with the code (F31): .env.example, Compose file, Dockerfile.

Nothing here needs Docker; it reads the files and the source tree.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from common.config import AppSettings, Tolerances

ROOT = Path(__file__).resolve().parents[2]
CODE_DIRS = [
    "backend",
    "common",
    "cad_engine",
    "cad_adapters",
    "cad_ir",
    "agent_core",
    "llm_gateway",
    "knowledge_engine",
    "engineering",
    "automation_engine",
    "cad_bridge",
    "storage",
    "scripts",
]
# Read by the code but not a setting a person sets in .env: internal protocol, developer hooks, desktop shell, tests.
NOT_FOR_ENV_FILE = {
    "CADSTUDIO_REQUEST_FILE",  # internal: path handed to the CAD process (C13)
    "CADSTUDIO_RUNTIME_PATH",  # internal: folder of the runtime package (C13)
    "CADSTUDIO_ALLOW_GROWTH",  # developer: pre-commit growth guard override
    "CADSTUDIO_DESKTOP_HOME",  # desktop shell settings folder, not the server
    "CADSTUDIO_TEST_DB",
    "CADSTUDIO_TEST_POSTGRES_URL",
}
SECRET_WORDS = ("SECRET", "KEY", "PASSWORD", "TOKEN")


def _env_example_values() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, _, value = line.partition("=")
            values[name.strip()] = value.strip()
    return values


def _names_read_by_the_code() -> set[str]:
    pattern = re.compile(r"[\"']((?:CADSTUDIO|ONSHAPE)_[A-Z0-9_]+|FREECAD_CMD)[\"']")
    names: set[str] = set()
    for folder in CODE_DIRS:
        for path in (ROOT / folder).rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            names.update(pattern.findall(path.read_text(encoding="utf-8")))
    for field in AppSettings.model_fields:
        if field == "tolerances":
            names.update(
                f"CADSTUDIO_TOLERANCES__{f.upper()}" for f in Tolerances.model_fields
            )
        else:
            names.add(f"CADSTUDIO_{field.upper()}")
    providers = yaml.safe_load(
        (ROOT / "configs" / "model_providers.yaml").read_text(encoding="utf-8")
    )
    names.update(
        p["api_key_env"]
        for p in providers["providers"].values()
        if p.get("api_key_env")
    )
    return {n for n in names if n not in NOT_FOR_ENV_FILE}


def test_env_example_lists_every_setting_the_code_reads_and_nothing_stale() -> None:
    documented = set(_env_example_values())
    read = _names_read_by_the_code()
    compose_only = {"CADSTUDIO_BIND", "CADSTUDIO_IMAGE_TAG", "POSTGRES_PASSWORD"}
    assert read - documented == set(), "read by the code but missing from .env.example"
    assert documented - read - compose_only == set(), "in .env.example but read nowhere"


def test_env_example_holds_no_secret_values() -> None:
    for name, value in _env_example_values().items():
        if any(word in name for word in SECRET_WORDS):
            assert value == "", f"{name} must be empty in the example file"


def test_every_compose_variable_is_documented_in_env_example() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    used = set(re.findall(r"\$\{([A-Z0-9_]+)", compose))
    assert used - set(_env_example_values()) == set()


def _compose() -> dict:
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))


def test_compose_services_and_profiles() -> None:
    services = _compose()["services"]
    assert set(services) == {"api", "postgres", "ollama"}
    assert "profiles" not in services["api"], "the API must start without any profile"
    assert services["postgres"]["profiles"] == ["postgres"]
    assert services["ollama"]["profiles"] == ["ollama"]
    # no job-queue or cache service (CLAUDE.md rule 12): the queue is in-process
    assert not {"redis", "celery", "worker", "chroma"} & set(services)


def test_compose_requires_the_signing_secret_and_publishes_on_loopback_by_default() -> (
    None
):
    api = _compose()["services"]["api"]
    assert api["environment"]["CADSTUDIO_AUTH_SECRET"].startswith(
        "${CADSTUDIO_AUTH_SECRET:?"
    )
    assert any(str(p).startswith("${CADSTUDIO_BIND:-127.0.0.1}:") for p in api["ports"])
    for service in ("postgres", "ollama"):
        for port in _compose()["services"][service]["ports"]:
            assert port.startswith("127.0.0.1:"), port


def test_compose_has_no_baked_in_password() -> None:
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert not re.search(r"POSTGRES_PASSWORD:\s*[\"']?(?!\$\{)\w", text)


def test_the_compose_provider_file_is_valid_and_points_at_the_ollama_service() -> None:
    from llm_gateway.config import load_providers_config

    config = load_providers_config(ROOT / "configs" / "model_providers.compose.yaml")
    assert config.providers["ollama"].base_url == "http://ollama:11434"
    assert config.privacy.allow_external_data_transfer is False


def test_dockerfile_runs_as_a_non_root_user_and_copies_no_secret() -> None:
    lines = (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines()
    code = [x.strip() for x in lines if x.strip() and not x.strip().startswith("#")]
    users = [x for x in code if x.upper().startswith("USER ")]
    assert users and users[-1].split()[1] not in {"root", "0"}
    assert not [
        x
        for x in code
        if x.upper().startswith(("COPY", "ADD")) and ".env" in x.split()[1:-1]
    ]
    assert not [
        x
        for x in code
        if re.match(r"(ENV|ARG)\s.*(SECRET|PASSWORD|TOKEN|API_KEY)=\S", x)
    ]
    assert any("scripts/container_start.py" in x for x in code if x.startswith("CMD"))


def test_dockerignore_keeps_secrets_and_local_state_out_of_the_image() -> None:
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    for entry in (".env", ".git", ".venv", "output", "tests"):
        assert entry in ignored
