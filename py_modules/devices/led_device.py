from abc import ABC, abstractmethod
from typing import Optional

from config import logger
from software_effects import BatteryEffect, DualityEffect, GradientEffect, PulseEffect, RainbowEffect
from utils import Color, RGBMode, RGBModeCapabilities


# Speed mapping for software effects
EFFECT_SPEED_MAPPING = {
    RGBMode.Pulse: {"low": 0.3, "medium": 0.6, "high": 1.2},
    RGBMode.Rainbow: {"low": 0.5, "medium": 1.0, "high": 2.0},
    RGBMode.Duality: {"low": 0.3, "medium": 0.6, "high": 1.2},
    RGBMode.Gradient: {"low": 0.1, "medium": 0.2, "high": 0.4},
}


def _get_effect_speed(mode: RGBMode, speed: str | None) -> float:
    mapping = EFFECT_SPEED_MAPPING.get(mode, {})
    default_speed = mapping.get("medium", 1.0)
    return mapping.get(speed or "medium", default_speed)


class LEDDevice(ABC):
    """Base abstract class for all LED devices"""

    @abstractmethod
    def set_color(
        self,
        mode: RGBMode | None = None,
        color: Color | None = None,
        color2: Color | None = None,
        zone_colors: dict | None = None,
        init: bool = False,
        brightness: int | None = None,
        speed: str | None = None,
        brightness_level: str | None = None,
        persist: bool = True,
        **kwargs,
    ):
        pass

    @abstractmethod
    def get_mode_capabilities(self) -> dict:
        pass

    @abstractmethod
    def get_suspend_mode(self) -> str:
        pass

    @abstractmethod
    def set_suspend_mode(self, mode: str) -> None:
        pass

    @abstractmethod
    def suspend(self, settings: dict = None) -> None:
        pass

    @abstractmethod
    def resume(self, settings: dict = None) -> None:
        pass

    def get_device_capabilities(self) -> dict:
        return {
            'zones': [
                {
                    'id': 'primary',
                    'name_key': 'ZONE_PRIMARY_NAME',
                }
            ],
            'power_led': False,
            'suspend_mode': True,
        }


class BaseLEDDevice(LEDDevice):
    """Base implementation of LEDDevice with common functionality."""

    def __init__(self):
        self._current_color: Color | None = None
        self._current_mode: RGBMode = RGBMode.Solid
        self._current_effect: Optional[
            PulseEffect | RainbowEffect | DualityEffect | GradientEffect | BatteryEffect
        ] = None

    @property
    def current_color(self) -> Color | None:
        return self._current_color

    @property
    def current_mode(self) -> RGBMode:
        return self._current_mode

    @property
    def hardware_supported_modes(self) -> list:
        return []

    @property
    def supports_software_fallback(self) -> bool:
        return True

    def is_current_software_mode(self) -> bool:
        return self._current_mode not in self.hardware_supported_modes

    def _set_solid_color(self, color: Color) -> None:
        self._current_color = color

    def stop_effects(self):
        if self._current_effect:
            self._current_effect.stop()
            self._current_effect = None

    def _set_hardware_color(
        self,
        mode: RGBMode | None = None,
        color: Color | None = None,
        color2: Color | None = None,
        init: bool = False,
        speed: str | None = None,
        brightness_level: str | None = None,
        brightness: int | None = None,
        **kwargs,
    ):
        raise NotImplementedError

    def set_color(
        self,
        mode: RGBMode | None = None,
        color: Color | None = None,
        color2: Color | None = None,
        zone_colors: dict | None = None,
        init: bool = False,
        brightness: int | None = None,
        speed: str | None = None,
        brightness_level: str | None = None,
        persist: bool = True,
        **kwargs,
    ):
        if not color:
            return

        if not mode:
            mode = self._current_mode

        if mode in self.hardware_supported_modes:
            try:
                logger.info(f"use hardware control: mode={mode}")
                self.stop_effects()
                self._set_hardware_color(
                    mode,
                    color,
                    color2,
                    init=init,
                    zone_colors=zone_colors,
                    brightness=brightness,
                    speed=speed,
                    brightness_level=brightness_level,
                    persist=persist,
                    **kwargs,
                )
                return
            except Exception as e:
                logger.error(e, exc_info=True)
                if not self.supports_software_fallback:
                    raise
                pass

        logger.info(f"use software control: mode={mode}")
        self.stop_effects()

        if mode == RGBMode.Pulse and color:
            effect_speed = _get_effect_speed(RGBMode.Pulse, speed)
            self._current_effect = PulseEffect(color, self._set_solid_color, speed=effect_speed)
            self._current_effect.start()
        elif mode == RGBMode.Rainbow:
            effect_speed = _get_effect_speed(RGBMode.Rainbow, speed)
            self._current_effect = RainbowEffect(self._set_solid_color, speed=effect_speed)
            self._current_effect.start()
        elif mode == RGBMode.Duality and color and color2:
            effect_speed = _get_effect_speed(RGBMode.Duality, speed)
            self._current_effect = DualityEffect(color, color2, self._set_solid_color, speed=effect_speed)
            self._current_effect.start()
        elif mode == RGBMode.Gradient and color and color2:
            effect_speed = _get_effect_speed(RGBMode.Gradient, speed)
            self._current_effect = GradientEffect(color, color2, self._set_solid_color, speed=effect_speed)
            self._current_effect.start()
        elif mode == RGBMode.Battery:
            self._current_effect = BatteryEffect(
                self._set_solid_color,
                base_brightness=brightness if brightness else 100,
            )
            self._current_effect.start()
        elif mode == RGBMode.Solid:
            self._set_solid_color(color)
        elif mode == RGBMode.Disabled:
            self._set_solid_color(Color(0, 0, 0))
        elif mode == RGBMode.Spiral:
            logger.warning("Spiral mode has no software fallback")
        else:
            self._set_solid_color(color)

        self._current_mode = mode

    def get_mode_capabilities(self) -> dict:
        return {
            RGBMode.Disabled: RGBModeCapabilities(
                mode=RGBMode.Disabled,
                color=False,
                color2=False,
                speed=False,
            ),
            RGBMode.Solid: RGBModeCapabilities(
                mode=RGBMode.Solid,
                color=True,
                color2=False,
                speed=False,
            ),
        }

    def get_suspend_mode(self) -> str:
        return ""

    def set_suspend_mode(self, mode: str) -> None:
        return

    def suspend(self, settings: dict = None) -> None:
        return

    def resume(self, settings: dict = None) -> None:
        return
