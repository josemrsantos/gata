"""The models the running command uses, role by role (Spec 059).

A command chooses them once, at its start; every stage reads its own role here. Before
any choice is made, the preferred models shipped with the program are used.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

from core.config_loader import load_providers_config
from core.types import LIST_ROLES, ModelSpec, ProvidersConfig
from llm.base import LLMProvider
from llm.claude import PANELIST_CLAUDE_EFFORT, ClaudeProvider
from llm.gemini import GeminiProvider
from llm.grok import GrokProvider

SHIPPED = Path(__file__).with_name("providers.yaml")

_active: ProvidersConfig | None = None
_notices: list[str] = []


def user_config() -> Path:
    """Where the file is created when none exists."""
    return Path.home() / ".gata" / "providers.yaml"


def find_providers_config() -> str | None:
    """Return path to providers.yaml using standard lookup order, or None.

    Order: ./providers.yaml (project/dev) → ~/.gata/providers.yaml (user install).
    """
    local = Path("providers.yaml")
    if local.exists():
        return str(local.resolve())
    if user_config().exists():
        return str(user_config())
    return None


def shipped() -> ProvidersConfig:
    config = load_providers_config(str(SHIPPED))
    if config is None:
        raise ValueError(f"the program's own {SHIPPED} is missing")
    return config


def fill_missing(config: ProvidersConfig) -> ProvidersConfig:
    """Give every role the file leaves out its preferred models."""
    defaults = shipped()
    return replace(
        config,
        **{
            role: getattr(config, role) or getattr(defaults, role)
            for role in LIST_ROLES
        },
    )


def activate(config: ProvidersConfig, notices: Iterable[str] = ()) -> None:
    global _active, _notices
    _active, _notices = config, list(notices)


def active() -> ProvidersConfig:
    return shipped() if _active is None else _active


def notices() -> list[str]:
    """The warnings of this command's model check, for its run.log files."""
    return list(_notices)


def reset() -> None:
    global _active
    _active = None
    _notices.clear()


def build_provider(spec: ModelSpec, panelist: bool = False) -> LLMProvider:
    """Instantiate the correct LLMProvider from a ModelSpec.

    Claude panelists request low effort (spec 054 amendment A); every other role
    keeps the model's default.
    """
    if spec.provider == "claude":
        return ClaudeProvider(
            spec.model,
            timeout=spec.timeout,
            effort=PANELIST_CLAUDE_EFFORT if panelist else None,
        )
    if spec.provider == "gemini":
        return GeminiProvider(spec.model, timeout=spec.timeout)
    if spec.provider == "grok":
        return GrokProvider(spec.model, timeout=spec.timeout)
    raise ValueError(f"unknown provider: {spec.provider!r}")
