import os
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple


class RGBMode(Enum):
    Disabled = "disabled"
    Solid = "solid"
    Rainbow = "rainbow"
    Pulse = "pulse"  # Breathing effect
    Spiral = "spiral"  # Rotating effect
    Duality = "duality"  # Dual-color alternating pulse
    Gradient = "gradient"  # Dual-color gradient transition
    Battery = "battery"
    Custom = "custom"


class RGBSpeed(Enum):
    """RGB animation speed levels"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass
class RGBModeCapabilities:
    """
    Describes the capabilities of an RGB mode.
    """

    mode: RGBMode
    color: bool = False
    color2: bool = False
    speed: bool = False
    brightness: bool = False
    brightness_level: bool = False
    zones: list | None = None

    def __post_init__(self):
        if self.zones is None:
            self.zones = ['primary']


class Color:
    """
    RGB color class with support for multiple initialization methods.
    """

    def __init__(self, r: int, g: int, b: int):
        self.R = self._validate_color_value(r)
        self.G = self._validate_color_value(g)
        self.B = self._validate_color_value(b)

    @classmethod
    def from_hex(cls, hex_str: str) -> 'Color':
        hex_str = hex_str.lstrip('#')
        r = int(hex_str[0:2], 16)
        g = int(hex_str[2:4], 16)
        b = int(hex_str[4:6], 16)
        return cls(r, g, b)

    @classmethod
    def from_hsv(cls, h: float, s: float, v: float) -> 'Color':
        h = h % 360
        c = v * s
        x = c * (1 - abs((h / 60) % 2 - 1))
        m = v - c

        if 0 <= h < 60:
            r, g, b = c, x, 0
        elif 60 <= h < 120:
            r, g, b = x, c, 0
        elif 120 <= h < 180:
            r, g, b = 0, c, x
        elif 180 <= h < 240:
            r, g, b = 0, x, c
        elif 240 <= h < 300:
            r, g, b = x, 0, c
        else:
            r, g, b = c, 0, x

        return cls(int((r + m) * 255), int((g + m) * 255), int((b + m) * 255))

    def _validate_color_value(self, value: int) -> int:
        if 0 <= value <= 255:
            return value
        raise ValueError(f"Color values must be between 0 and 255, got {value}")

    def to_hex(self) -> str:
        return f"{self.R:02X}{self.G:02X}{self.B:02X}"

    def hex(self) -> str:
        return self.to_hex()

    def to_hsv(self) -> Tuple[float, float, float]:
        r, g, b = self.R / 255.0, self.G / 255.0, self.B / 255.0
        max_val = max(r, g, b)
        min_val = min(r, g, b)
        diff = max_val - min_val

        v = max_val
        s = 0 if max_val == 0 else diff / max_val

        if diff == 0:
            h = 0
        elif max_val == r:
            h = 60 * (((g - b) / diff) % 6)
        elif max_val == g:
            h = 60 * (((b - r) / diff) + 2)
        else:
            h = 60 * (((r - g) / diff) + 4)

        return (h, s, v)

    def __str__(self) -> str:
        return f"Color(R={self.R}, G={self.G}, B={self.B})"

    def __repr__(self) -> str:
        return f"Color({self.R}, {self.G}, {self.B})"

    def __eq__(self, other) -> bool:
        if not isinstance(other, Color):
            return False
        return self.R == other.R and self.G == other.G and self.B == other.B


def _find_battery_device() -> Optional[str]:
    power_supply_path = "/sys/class/power_supply"
    try:
        for device in os.listdir(power_supply_path):
            device_type_path = os.path.join(power_supply_path, device, "type")
            if os.path.exists(device_type_path):
                with open(device_type_path, "r") as f:
                    if f.read().strip() == "Battery":
                        return device
        return None
    except (FileNotFoundError, IOError):
        return None


def get_battery_info() -> Tuple[int, bool]:
    battery_device = _find_battery_device()
    if not battery_device:
        return -1, False

    power_supply_path = "/sys/class/power_supply"
    battery_path = os.path.join(power_supply_path, battery_device)

    try:
        with open(os.path.join(battery_path, "capacity"), "r") as f:
            percentage = int(f.read().strip())
            if not 0 <= percentage <= 100:
                percentage = -1
    except (FileNotFoundError, ValueError, IOError):
        percentage = -1

    try:
        with open(os.path.join(battery_path, "status"), "r") as f:
            status = f.read().strip()
            is_charging = status == "Charging"
    except (FileNotFoundError, IOError):
        is_charging = False

    return percentage, is_charging


def get_battery_percentage() -> int:
    percentage, _ = get_battery_info()
    return percentage


def is_battery_charging() -> bool:
    _, is_charging = get_battery_info()
    return is_charging


def get_env():
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = ""
    return env
