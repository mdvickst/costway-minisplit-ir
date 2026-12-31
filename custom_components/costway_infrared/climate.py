"""Climate entity for the Costway minisplit."""

from __future__ import annotations

import logging

from homeassistant.components.climate import (
    ATTR_FAN_MODE,
    ATTR_SWING_HORIZONTAL_MODE,
    ATTR_SWING_MODE,
    FAN_AUTO,
    FAN_HIGH,
    FAN_LOW,
    FAN_MEDIUM,
    SWING_OFF,
    SWING_ON,
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, STATE_UNAVAILABLE, UnitOfTemperature
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    CONF_EMITTER,
    CONF_NAME,
    CONF_RECEIVER,
    DOMAIN,
    MAX_TEMP_F,
    MIN_TEMP_F,
    TEMP_STEP_F,
)
from .encoder import CostwayEncoder, CostwayState
from .receive import decode_timings, frame_to_state
from .transmit import (
    async_get_receiver_ids,
    async_send_timings,
    async_subscribe_receiver,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up the climate entity from a config entry."""
    encoder: CostwayEncoder = hass.data[DOMAIN][entry.entry_id]
    _LOGGER.debug(
        "Setting up Costway climate: emitter=%r, receiver=%r",
        entry.data.get(CONF_EMITTER),
        entry.data.get(CONF_RECEIVER),
    )
    async_add_entities(
        [
            CostwayClimate(
                entry.entry_id,
                entry.data.get(CONF_NAME, "Costway Minisplit"),
                entry.data[CONF_EMITTER],
                encoder,
                entry.data.get(CONF_RECEIVER),
            )
        ]
    )


class CostwayClimate(RestoreEntity, ClimateEntity):
    """Optimistic, fire-and-forget climate entity for the Costway minisplit."""

    _attr_has_entity_name = True
    _attr_name = None
    # HA 2026.12 renamed the temperature members to native_*; the old names stop
    # working in 2027.11. Older releases only read the old names, so provide both
    # (HA prefers the native one and does not warn when both are defined).
    _attr_native_temperature_unit = UnitOfTemperature.FAHRENHEIT
    _attr_temperature_unit = UnitOfTemperature.FAHRENHEIT
    _attr_min_temp = MIN_TEMP_F
    _attr_max_temp = MAX_TEMP_F
    _attr_target_temperature_step = TEMP_STEP_F
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.COOL, HVACMode.HEAT]
    _attr_fan_modes = [FAN_AUTO, FAN_LOW, FAN_MEDIUM, FAN_HIGH]
    _attr_swing_modes = [SWING_OFF, SWING_ON]
    _attr_swing_horizontal_modes = [SWING_OFF, SWING_ON]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.SWING_MODE
        | ClimateEntityFeature.SWING_HORIZONTAL_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(
        self,
        entry_id: str,
        name: str,
        emitter_entity_id: str,
        encoder: CostwayEncoder,
        receiver_entity_id: str | None = None,
    ) -> None:
        self._encoder = encoder
        self._emitter_entity_id = emitter_entity_id
        self._receiver_entity_id = receiver_entity_id
        self._remove_signal_subscription: CALLBACK_TYPE | None = None
        self._attr_unique_id = entry_id
        self._attr_device_info = {"identifiers": {(DOMAIN, entry_id)}, "name": name}
        self._attr_hvac_mode = HVACMode.OFF
        self._target_temp_f = 72
        self._attr_fan_mode = FAN_AUTO
        self._attr_swing_mode = SWING_OFF
        self._attr_swing_horizontal_mode = SWING_OFF

    @property
    def native_target_temperature(self) -> int:
        """Return the setpoint in Fahrenheit (HA 2026.12+)."""
        return self._target_temp_f

    @property
    def target_temperature(self) -> int:
        """Return the setpoint in Fahrenheit (HA before 2026.12)."""
        return self._target_temp_f

    async def async_added_to_hass(self) -> None:
        """Restore previous optimistic state."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            if last.state in (HVACMode.OFF, HVACMode.COOL, HVACMode.HEAT):
                self._attr_hvac_mode = HVACMode(last.state)
            temp = last.attributes.get(ATTR_TEMPERATURE)
            if temp is not None:
                self._target_temp_f = int(temp)
            fan = last.attributes.get(ATTR_FAN_MODE)
            if fan in self._attr_fan_modes:
                self._attr_fan_mode = fan
            swing = last.attributes.get(ATTR_SWING_MODE)
            if swing in self._attr_swing_modes:
                self._attr_swing_mode = swing
            swing_h = last.attributes.get(ATTR_SWING_HORIZONTAL_MODE)
            if swing_h in self._attr_swing_horizontal_modes:
                self._attr_swing_horizontal_mode = swing_h
        if not self._receiver_entity_id:
            _LOGGER.info(
                "%s: no IR receiver configured; physical-remote state sync is "
                "disabled. Use the integration's Reconfigure option to set one.",
                self.entity_id,
            )
            return

        available = async_get_receiver_ids(self.hass)
        _LOGGER.info(
            "%s: enabling remote sync via receiver %r. Infrared receivers Home "
            "Assistant currently sees: %s",
            self.entity_id,
            self._receiver_entity_id,
            available or "(none)",
        )
        if self._receiver_entity_id not in available:
            _LOGGER.warning(
                "%s: configured receiver %r is not among the available infrared "
                "receivers %s. Will keep watching in case it loads later.",
                self.entity_id,
                self._receiver_entity_id,
                available or "(none)",
            )

        # Track the receiver's availability and (re)subscribe when it is ready.
        # The receiver entity (e.g. ESPHome) may load after us, so an eager
        # one-shot subscribe is not reliable.
        self.async_on_remove(
            async_track_state_change_event(
                self.hass,
                [self._receiver_entity_id],
                self._async_receiver_state_changed,
            )
        )
        self.async_on_remove(self._async_unsubscribe_receiver)
        self._async_update_receiver_subscription()

    @callback
    def _async_receiver_state_changed(self, _event: Event) -> None:
        self._async_update_receiver_subscription()

    @callback
    def _async_update_receiver_subscription(self) -> None:
        """(Re)subscribe to the receiver whenever it is available."""
        state = self.hass.states.get(self._receiver_entity_id)
        available = state is not None and state.state != STATE_UNAVAILABLE
        if not available:
            self._async_unsubscribe_receiver()
            return
        if self._remove_signal_subscription is not None:
            return
        try:
            self._remove_signal_subscription = async_subscribe_receiver(
                self.hass, self._receiver_entity_id, self._handle_ir_signal
            )
        except Exception:  # noqa: BLE001 - surface any subscribe failure
            _LOGGER.exception(
                "%s: failed to subscribe to IR receiver %r",
                self.entity_id,
                self._receiver_entity_id,
            )
            return
        _LOGGER.info(
            "%s: subscribed to IR receiver %r; listening for remote presses",
            self.entity_id,
            self._receiver_entity_id,
        )

    @callback
    def _async_unsubscribe_receiver(self) -> None:
        if self._remove_signal_subscription is not None:
            self._remove_signal_subscription()
            self._remove_signal_subscription = None

    @callback
    def _handle_ir_signal(self, signal) -> None:
        """Sync state from an IR frame seen by the receiver (e.g. the remote).

        Frames that fail header/checksum validation are ignored, so unrelated
        IR traffic is harmless. Echoes of our own transmissions decode to the
        state we just set, making this a no-op for them.
        """
        timings = getattr(signal, "timings", None)
        _LOGGER.info(
            "%s: IR signal received from %r: modulation=%s, %s timings",
            self.entity_id,
            self._receiver_entity_id,
            getattr(signal, "modulation", None),
            len(timings) if timings is not None else "no",
        )
        _LOGGER.debug("%s: raw timings=%s", self.entity_id, timings)
        if timings is None:
            return
        frame = decode_timings(timings)
        if frame is None:
            _LOGGER.debug(
                "%s: signal did not decode as a Costway frame (ignored)",
                self.entity_id,
            )
            return
        state = frame_to_state(frame)
        if state is None:
            _LOGGER.debug(
                "%s: decoded frame %s but values were implausible (ignored)",
                self.entity_id,
                [f"0x{b:02X}" for b in frame],
            )
            return
        _LOGGER.debug(
            "%s: decoded remote frame %s -> %s",
            self.entity_id,
            [f"0x{b:02X}" for b in frame],
            state,
        )
        if not state.power:
            # The off frame carries fixed defaults, not real state — only
            # update the power aspect.
            self._attr_hvac_mode = HVACMode.OFF
        else:
            self._attr_hvac_mode = (
                HVACMode.HEAT if state.mode == "heat" else HVACMode.COOL
            )
            self._target_temp_f = max(
                MIN_TEMP_F, min(MAX_TEMP_F, state.target_temp_f)
            )
            self._attr_fan_mode = state.fan
            self._attr_swing_mode = SWING_ON if state.swing_vertical else SWING_OFF
            self._attr_swing_horizontal_mode = (
                SWING_ON if state.swing_horizontal else SWING_OFF
            )
        self.async_write_ha_state()

    def _current_state(self) -> CostwayState:
        return CostwayState(
            power=self._attr_hvac_mode != HVACMode.OFF,
            target_temp_f=self._target_temp_f,
            mode="heat" if self._attr_hvac_mode == HVACMode.HEAT else "cool",
            fan=self._attr_fan_mode,
            swing_vertical=self._attr_swing_mode == SWING_ON,
            swing_horizontal=self._attr_swing_horizontal_mode == SWING_ON,
        )

    async def _transmit(self, state: CostwayState, command: str = "setpoint") -> None:
        await async_send_timings(
            self.hass, self._emitter_entity_id, self._encoder.encode(state, command)
        )

    async def async_set_temperature(self, **kwargs) -> None:
        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is None:
            return
        self._target_temp_f = max(MIN_TEMP_F, min(MAX_TEMP_F, int(temp)))
        if self._attr_hvac_mode == HVACMode.OFF:
            self._attr_hvac_mode = HVACMode.COOL
        await self._transmit(self._current_state())
        self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        self._attr_hvac_mode = hvac_mode
        await self._transmit(self._current_state(), command="mode")
        self.async_write_ha_state()

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        self._attr_fan_mode = fan_mode
        if self._attr_hvac_mode == HVACMode.OFF:
            self._attr_hvac_mode = HVACMode.COOL
        await self._transmit(self._current_state(), command="fan")
        self.async_write_ha_state()

    async def async_set_swing_mode(self, swing_mode: str) -> None:
        self._attr_swing_mode = swing_mode
        if self._attr_hvac_mode == HVACMode.OFF:
            self._attr_hvac_mode = HVACMode.COOL
        await self._transmit(self._current_state(), command="swing_vertical")
        self.async_write_ha_state()

    async def async_set_swing_horizontal_mode(self, swing_horizontal_mode: str) -> None:
        self._attr_swing_horizontal_mode = swing_horizontal_mode
        if self._attr_hvac_mode == HVACMode.OFF:
            self._attr_hvac_mode = HVACMode.COOL
        await self._transmit(self._current_state(), command="swing_horizontal")
        self.async_write_ha_state()

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.COOL)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)
