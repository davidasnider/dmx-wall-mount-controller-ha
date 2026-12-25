"""Support for DiodeLED DMX Controller Lights."""

from typing import Any, ClassVar

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    EFFECT_OFF,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    CMD_TYPE_BRIGHTNESS,
    CMD_TYPE_EFFECT,
    CMD_TYPE_POWER,
    CMD_TYPE_RED,
    DOMAIN,
    EFFECTS,
    LOGGER,
)
from .entity import (
    async_run_to_completion,
    async_send,
    configured_zones,
    device_info,
    zone_unique_id,
)

# The command type that carries each state attribute to the hardware. Red stands
# for the whole color: the three channels are always queued together.
_COMMAND_FOR_ATTRIBUTE: dict[str, tuple[int, ...]] = {
    "_attr_is_on": tuple(CMD_TYPE_POWER),
    "_attr_brightness": tuple(CMD_TYPE_BRIGHTNESS),
    "_attr_rgb_color": tuple(CMD_TYPE_RED),
    "_attr_effect": tuple(CMD_TYPE_EFFECT),
    "_effect_resumes": tuple(CMD_TYPE_EFFECT),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the DiodeLED DMX Controller light platform."""
    controller = hass.data[DOMAIN][entry.entry_id]

    async_add_entities(
        [DiodLEDLight(controller, entry, zone) for zone in configured_zones(entry)]
    )


class DiodLEDLight(LightEntity, RestoreEntity):
    """Representation of a DiodeLED DMX Light."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    # The controller is write-only: it never reports its state, so the state
    # shown is the last one sent. assumed_state makes the UI offer separate
    # on/off controls so users can resync a light that drifted.
    _attr_assumed_state = True
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes: ClassVar[set[ColorMode]] = {ColorMode.RGB}
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_icon = "mdi:led-strip-variant"

    def __init__(self, controller: Any, entry: ConfigEntry, zone: int = 1) -> None:
        """Initialize the light."""
        self._controller = controller
        self._zone = zone
        # Zone 1 is the device's main light and takes the device name; the
        # other zones are named after their zone ("<device> Zone 2").
        self._attr_name = None if zone == 1 else f"Zone {zone}"
        self._attr_unique_id = zone_unique_id(entry.entry_id, zone)
        self._attr_device_info = device_info(entry)

        # State tracking (Optimistic)
        self._attr_is_on = False
        self._attr_brightness = 255
        self._attr_rgb_color = (254, 254, 254)
        self._attr_effect = None
        self._attr_effect_list = [EFFECT_OFF, *EFFECTS]
        # True when an effect was cleared while the light was off: the hardware
        # resumes it at power-on, so the next power-on must also stop it.
        self._effect_resumes = False

        # What the calls still being sent will lead to. Only valid while
        # _active_calls is not zero; otherwise the attributes above are current.
        self._active_calls = 0
        self._requested_on = False
        self._requested_effect: str | None = None
        self._requested_rgb_color = self._attr_rgb_color

    async def async_added_to_hass(self) -> None:
        """Restore the last known state, since the hardware cannot report it."""
        await super().async_added_to_hass()

        last_state = await self.async_get_last_state()
        if last_state is None:
            return

        # Nothing is sent to the hardware here: the controller keeps its own
        # output across a Home Assistant restart.
        self._attr_is_on = last_state.state == STATE_ON
        attributes = last_state.attributes
        # HA only reports brightness/color/effect while the light is on, so
        # these are absent after an "off" state and the defaults are kept.
        if (brightness := attributes.get(ATTR_BRIGHTNESS)) is not None:
            self._attr_brightness = brightness
        if (rgb_color := attributes.get(ATTR_RGB_COLOR)) is not None:
            # Restored attributes come back from JSON as a list.
            self._attr_rgb_color = tuple(rgb_color)
        effect = attributes.get(ATTR_EFFECT)
        if effect in self._attr_effect_list and effect != EFFECT_OFF:
            self._attr_effect = effect

    async def _async_send_state(
        self,
        commands: list,
        changes: dict[str, Any],
    ) -> None:
        """Send commands, then store the state changes that took effect.

        ``changes`` maps an attribute to its new value. Only attributes this
        call changed are listed, so overlapping calls cannot overwrite each
        other's results. A failed send raises and stores nothing.
        """
        if not self._active_calls:
            self._requested_on = self._attr_is_on
            self._requested_effect = self._attr_effect
            self._requested_rgb_color = self._attr_rgb_color
        self._requested_on = changes.get("_attr_is_on", self._requested_on)
        self._requested_effect = changes.get("_attr_effect", self._requested_effect)
        self._requested_rgb_color = changes.get(
            "_attr_rgb_color", self._requested_rgb_color
        )

        self._active_calls += 1
        await async_run_to_completion(self._async_finish_call(commands, changes))

    async def _async_finish_call(self, commands: list, changes: dict[str, Any]) -> None:
        """Wait for the commands, then store what took effect."""
        try:
            superseded = (
                await async_send(self._controller, commands)
                if commands
                else frozenset()
            )
        finally:
            self._active_calls -= 1

        for attribute, value in changes.items():
            if _COMMAND_FOR_ATTRIBUTE[attribute] in superseded:
                continue
            setattr(self, attribute, value)
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on.

        Note (intended behavior): an explicit ``turn_on(effect=EFFECT_OFF)``
        ("off") is the one kwarg combination that does not power on a light
        that is already off — it only clears the stored effect state, and the
        next power-on stops the effect. On a light that is on, clearing an
        active effect stops it and restores the last color; the light stays on.
        """
        # Note: All updates are optimistic. The changes are collected here and
        # only stored once the commands were sent, so a failed send does not
        # leave HA showing a state the hardware never reached.
        changes: dict[str, Any] = {}

        # Branches that reason about the hardware (e.g. clearing an effect)
        # need the state before this call, including calls still being sent.
        if self._active_calls:
            was_on, active_effect = self._requested_on, self._requested_effect
            last_rgb_color = self._requested_rgb_color
        else:
            was_on, active_effect = self._attr_is_on, self._attr_effect
            last_rgb_color = self._attr_rgb_color
        had_effect = active_effect not in (None, EFFECT_OFF) or self._effect_resumes
        effect = kwargs.get(ATTR_EFFECT)
        LOGGER.debug("Turn On call received for %s", self._attr_name)

        commands = []

        if ATTR_BRIGHTNESS in kwargs:
            brightness = kwargs[ATTR_BRIGHTNESS]
            changes["_attr_brightness"] = brightness
            LOGGER.debug("Setting brightness on %s to %s", self._attr_name, brightness)
            commands.append(
                self._controller.get_brightness_command(brightness, zone=self._zone)
            )

        if ATTR_RGBW_COLOR in kwargs:
            # Conversion logic: Mix W into RGB as the hardware white channel is non-functional
            r, g, b, w = kwargs[ATTR_RGBW_COLOR]
            LOGGER.debug(
                "RGBW color was requested for %s, but the hardware dedicated white channel "
                "is non-functional. Converting to RGB by mixing white channel into RGB.",
                self._attr_name,
            )
            kwargs[ATTR_RGB_COLOR] = (
                min(255, r + w),
                min(255, g + w),
                min(255, b + w),
            )

        # Power-on is sent on every turn_on, even when the light is believed to
        # be on: the controller cannot report its state, so HA's view can be
        # stale (e.g. after a restore or a press on the wall panel). Verified on
        # hardware: color/brightness commands are ignored while the output is
        # off (not stored for later), and a repeated power-on leaves the current
        # output unchanged.
        # The exception: do not power on a light only to clear its effect.
        send_power = effect != EFFECT_OFF or (had_effect and was_on)

        if had_effect and effect not in EFFECTS:
            if not send_power:
                changes["_effect_resumes"] = True
            elif (
                effect == EFFECT_OFF or ATTR_RGB_COLOR in kwargs or self._effect_resumes
            ):
                LOGGER.debug("Stopping effect on %s", self._attr_name)
                commands.append(
                    self._controller.get_effect_stop_command(zone=self._zone)
                )
                changes["_attr_effect"] = None
                changes["_effect_resumes"] = False
                # The stop command freezes the light on whatever color the effect
                # had reached, so send the last color again to keep the hardware
                # and HA's state in agreement.
                kwargs.setdefault(ATTR_RGB_COLOR, last_rgb_color)

        if ATTR_RGB_COLOR in kwargs:
            # Clamp values to 254 as hardware forbids 255.
            # Storing clamped values so HA state reflects reality.
            r, g, b = kwargs[ATTR_RGB_COLOR]
            r, g, b = (min(r, 254), min(g, 254), min(b, 254))
            changes["_attr_rgb_color"] = (r, g, b)

            LOGGER.debug(
                "Setting RGB on %s to R:%s G:%s B:%s", self._attr_name, r, g, b
            )
            # Send only R, G, B commands: the hardware white channel is
            # non-functional (white is mixed into RGB instead), so a white
            # command would only cost one more connection and throttle delay.
            commands.extend(self._controller.get_rgb_commands(r, g, b, zone=self._zone))

        if effect in EFFECTS:
            LOGGER.debug("Setting Effect on %s to %s", self._attr_name, effect)
            commands.append(
                self._controller.get_effect_command(effect, zone=self._zone)
            )
            changes["_attr_effect"] = effect
            changes["_effect_resumes"] = False
        elif effect == EFFECT_OFF:
            changes["_attr_effect"] = None

        if send_power:
            # Power must come first: commands sent while the output is off are lost.
            commands.insert(
                0, self._controller.get_power_command(True, zone=self._zone)
            )
            changes["_attr_is_on"] = True

        await self._async_send_state(commands, changes)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the light off."""
        LOGGER.debug("Turn Off call received for %s", self._attr_name)
        await self._async_send_state(
            [self._controller.get_power_command(False, zone=self._zone)],
            {"_attr_is_on": False},
        )
