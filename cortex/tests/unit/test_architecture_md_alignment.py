"""The page about the architecture names the services and every port that is opened."""

from __future__ import annotations

from pathlib import Path

from cortex.libs.config import ports

PAGE = Path(__file__).resolve().parents[3] / "docs" / "architecture.md"
SERVICES = {"api_gateway", "consent", "context_engine", "eval", "intervention_engine", "llm_engine"}


def test_it_names_the_services_and_the_ports() -> None:
    text = PAGE.read_text(encoding="utf-8")
    opened = {str(ports.HTTP_API_PORT), str(ports.WEBSOCKET_PORT)}
    assert {name for name in SERVICES | opened if name not in text} == set()
