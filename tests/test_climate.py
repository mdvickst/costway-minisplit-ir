from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.components.climate import HVACMode

from custom_components.costway_infrared.climate import CostwayClimate
from custom_components.costway_infrared.encoder import CostwayState


class FakeEncoder:
    def __init__(self):
        self.last_state = None
        self.last_command = None

    def encode(self, state: CostwayState, command: str = "setpoint"):
        self.last_state = state
        self.last_command = command
        return [1, 2, 3]


def _make_entity(hass):
    enc = FakeEncoder()
    entity = CostwayClimate("entry1", "Costway", "infrared.studio", enc)
    entity.hass = hass
    # Bare entity isn't registered with the entity platform, so writing state
    # would fail; neutralize it for these unit tests.
    entity.async_write_ha_state = lambda: None
    return entity, enc


@pytest.mark.asyncio
async def test_set_temperature_sends_and_updates_state(hass):
    entity, enc = _make_entity(hass)
    with patch(
        "custom_components.costway_infrared.climate.async_send_timings",
        new=AsyncMock(),
    ) as mock_send:
        await entity.async_set_temperature(temperature=72)
    assert entity.target_temperature == 72
    assert enc.last_state == CostwayState(power=True, target_temp_f=72)
    assert mock_send.await_count == 1


@pytest.mark.asyncio
async def test_turn_off_sends_power_off(hass):
    entity, enc = _make_entity(hass)
    with patch(
        "custom_components.costway_infrared.climate.async_send_timings",
        new=AsyncMock(),
    ):
        await entity.async_set_hvac_mode(HVACMode.OFF)
    assert entity.hvac_mode == HVACMode.OFF
    assert enc.last_state.power is False


@pytest.mark.asyncio
async def test_set_temperature_clamps_to_range(hass):
    entity, _enc = _make_entity(hass)
    with patch(
        "custom_components.costway_infrared.climate.async_send_timings",
        new=AsyncMock(),
    ):
        await entity.async_set_temperature(temperature=200)
    assert entity.target_temperature == 86  # MAX_TEMP_F


@pytest.mark.asyncio
async def test_heat_mode_threads_mode_into_state(hass):
    entity, enc = _make_entity(hass)
    with patch(
        "custom_components.costway_infrared.climate.async_send_timings",
        new=AsyncMock(),
    ):
        await entity.async_set_hvac_mode(HVACMode.HEAT)
        await entity.async_set_temperature(temperature=68)
    assert entity.hvac_mode == HVACMode.HEAT
    assert enc.last_state == CostwayState(power=True, target_temp_f=68, mode="heat")


@pytest.mark.asyncio
async def test_heat_then_cool_switches_mode(hass):
    entity, enc = _make_entity(hass)
    with patch(
        "custom_components.costway_infrared.climate.async_send_timings",
        new=AsyncMock(),
    ):
        await entity.async_set_hvac_mode(HVACMode.HEAT)
        assert enc.last_state.mode == "heat"
        await entity.async_set_hvac_mode(HVACMode.COOL)
    assert enc.last_state.mode == "cool"


@pytest.mark.asyncio
async def test_set_fan_mode_uses_fan_command(hass):
    entity, enc = _make_entity(hass)
    with patch(
        "custom_components.costway_infrared.climate.async_send_timings",
        new=AsyncMock(),
    ):
        await entity.async_set_fan_mode("low")
    assert entity.fan_mode == "low"
    assert enc.last_state.fan == "low"
    assert enc.last_command == "fan"
    # Setting fan while off turns the unit on (Cool).
    assert enc.last_state.power is True


@pytest.mark.asyncio
async def test_set_swing_modes(hass):
    entity, enc = _make_entity(hass)
    with patch(
        "custom_components.costway_infrared.climate.async_send_timings",
        new=AsyncMock(),
    ):
        await entity.async_set_swing_mode("on")
        assert enc.last_state.swing_vertical is True
        assert enc.last_command == "swing_vertical"
        await entity.async_set_swing_horizontal_mode("on")
    assert entity.swing_horizontal_mode == "on"
    assert enc.last_state.swing_horizontal is True
    assert enc.last_command == "swing_horizontal"


class FakeSignal:
    def __init__(self, timings):
        self.timings = timings
        self.modulation = 38000


def _signed(timings):
    return [v if i % 2 == 0 else -v for i, v in enumerate(timings)]


@pytest.mark.asyncio
async def test_received_remote_frame_syncs_state(hass):
    from custom_components.costway_infrared.encoder import ComputedEncoder

    entity, _enc = _make_entity(hass)
    real = ComputedEncoder()
    # Simulate the physical remote setting Heat / 68F / fan high / vswing on.
    remote_state = CostwayState(
        power=True, target_temp_f=68, mode="heat", fan="high", swing_vertical=True
    )
    entity._handle_ir_signal(FakeSignal(_signed(real.encode(remote_state))))
    assert entity.hvac_mode == HVACMode.HEAT
    assert entity.target_temperature == 68
    assert entity.fan_mode == "high"
    assert entity.swing_mode == "on"
    assert entity.swing_horizontal_mode == "off"


@pytest.mark.asyncio
async def test_received_power_off_only_sets_off(hass):
    from custom_components.costway_infrared.encoder import ComputedEncoder

    entity, _enc = _make_entity(hass)
    entity._attr_hvac_mode = HVACMode.HEAT
    entity._attr_target_temperature = 68
    entity._attr_fan_mode = "high"
    real = ComputedEncoder()
    off = CostwayState(power=False, target_temp_f=75)
    entity._handle_ir_signal(FakeSignal(_signed(real.encode(off))))
    # Off frame carries fixed defaults; only power should change.
    assert entity.hvac_mode == HVACMode.OFF
    assert entity.target_temperature == 68
    assert entity.fan_mode == "high"


@pytest.mark.asyncio
async def test_unrelated_ir_signal_is_ignored(hass):
    entity, _enc = _make_entity(hass)
    entity._attr_hvac_mode = HVACMode.COOL
    entity._attr_target_temperature = 71
    # NEC 32-bit TV remote burst: decoder must reject it, state untouched.
    entity._handle_ir_signal(FakeSignal([9000, -4500] + [560, -560] * 32 + [560]))
    assert entity.hvac_mode == HVACMode.COOL
    assert entity.target_temperature == 71


@pytest.mark.asyncio
async def test_subscribes_only_when_receiver_available(hass):
    from unittest.mock import MagicMock

    enc = FakeEncoder()
    entity = CostwayClimate("e1", "Costway", "infrared.studio", enc, "infrared.rx")
    entity.hass = hass
    unsub = MagicMock()
    with patch(
        "custom_components.costway_infrared.climate.async_subscribe_receiver",
        return_value=unsub,
    ) as sub:
        # Receiver not present / unavailable -> no subscription.
        hass.states.async_set("infrared.rx", "unavailable")
        entity._async_update_receiver_subscription()
        assert sub.call_count == 0

        # Receiver becomes available -> subscribe exactly once (idempotent).
        hass.states.async_set("infrared.rx", "2026-06-01T00:00:00.000")
        entity._async_update_receiver_subscription()
        entity._async_update_receiver_subscription()
        assert sub.call_count == 1

        # Receiver goes away -> unsubscribe.
        hass.states.async_set("infrared.rx", "unavailable")
        entity._async_update_receiver_subscription()
        assert unsub.call_count == 1
