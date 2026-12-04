"""Test helpers from whichever test harness is installed.

Home Assistant 2026.11 and later publish pytest-homeassistant. Before that there is only
pytest-homeassistant-custom-component, which the oldest supported release is tested with
(requirements_test_min.txt). Both have the same helpers under a different package name.
"""

from __future__ import annotations

try:
    from pytest_homeassistant.common import (
        MockConfigEntry,
        async_fire_time_changed,
        mock_restore_cache,
        mock_restore_cache_with_extra_data,
    )
    from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
    from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker
    from pytest_homeassistant.typing import ClientSessionGenerator
except ImportError:
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        async_fire_time_changed,
        mock_restore_cache,
        mock_restore_cache_with_extra_data,
    )
    from pytest_homeassistant_custom_component.components.diagnostics import (
        get_diagnostics_for_config_entry,
    )
    from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
    from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

__all__ = [
    "AiohttpClientMocker",
    "ClientSessionGenerator",
    "MockConfigEntry",
    "async_fire_time_changed",
    "get_diagnostics_for_config_entry",
    "mock_restore_cache",
    "mock_restore_cache_with_extra_data",
]
