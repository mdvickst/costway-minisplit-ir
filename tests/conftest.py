"""Pytest fixtures for the Costway Infrared integration."""

import pytest

try:
    import pytest_homeassistant_custom_component  # noqa: F401

    _HAS_HA = True
except ImportError:
    _HAS_HA = False


if _HAS_HA:

    @pytest.fixture(autouse=True)
    def auto_enable_custom_integrations(enable_custom_integrations):
        """Enable loading custom integrations in all tests."""
        yield
