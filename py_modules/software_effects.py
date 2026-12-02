import math
import threading
import time
from typing import Callable, Optional

from config import logger, SOFTWARE_EFFECT_UPDATE_RATE
from utils import Color, get_battery_info


def hsv_to_rgb(h: float, s: float, v: float) -> Color:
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

    return Color(int((r + m) * 255), int((g + m) * 255), int((b + m) * 255))


class SoftwareEffect:
    def __init__(self):
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def start(self):
        with self._lock:
            if not self._running:
                self._running = True
                self._thread = threading.Thread(target=self._run)
                self._thread.daemon = True
                self._thread.start()

    def stop(self):
        with self._lock:
            self._running = False
            if self._thread:
                self._thread.join()
                self._thread = None

    def _run(self):
        pass


class PulseEffect(SoftwareEffect):
    def __init__(
        self,
        base_color: Color,
        set_color_callback: Callable[[Color], None],
        speed: float = 0.6,
        hold_time: float = 1.0,
        update_rate: float = SOFTWARE_EFFECT_UPDATE_RATE,
    ):
        super().__init__()
        self.base_color = base_color
        self.set_color_callback = set_color_callback
        self.speed = speed
        self.hold_time = hold_time
        self.update_rate = update_rate

    def _apply_brightness(self, color: Color, brightness: float) -> Color:
        return Color(
            int(color.R * brightness),
            int(color.G * brightness),
            int(color.B * brightness),
        )

    def _run(self):
        sleep_time = 1.0 / self.update_rate
        state = "up"
        hold_end = 0
        phase = 0

        while self._running:
            current_time = time.time()

            if state == "up":
                phase = (phase + self.speed * math.pi * sleep_time) % (2 * math.pi)
                brightness = (math.sin(phase) + 1) / 2
                if brightness > 0.99:
                    state = "hold_high"
                    hold_end = current_time + self.hold_time
                    brightness = 1.0

            elif state == "hold_high":
                brightness = 1.0
                if current_time >= hold_end:
                    state = "down"
                    phase = math.pi / 2

            elif state == "down":
                phase = (phase + self.speed * math.pi * sleep_time) % (2 * math.pi)
                brightness = (math.sin(phase) + 1) / 2
                if brightness < 0.01:
                    state = "hold_low"
                    hold_end = current_time + self.hold_time
                    brightness = 0.0

            else:
                brightness = 0.0
                if current_time >= hold_end:
                    state = "up"
                    phase = 3 * math.pi / 2

            current_color = self._apply_brightness(self.base_color, brightness)
            self.set_color_callback(current_color)
            time.sleep(sleep_time)


class RainbowEffect(SoftwareEffect):
    def __init__(
        self,
        set_color_callback: Callable[[Color], None],
        speed: float = 1.0,
        update_rate: float = SOFTWARE_EFFECT_UPDATE_RATE,
    ):
        super().__init__()
        self.set_color_callback = set_color_callback
        self.speed = speed
        self._hue = 0.0
        self.update_rate = update_rate

    def _run(self):
        start_time = time.time()
        while self._running:
            sleep_time = 1.0 / self.update_rate
            current_time = time.time() - start_time
            hue = (current_time * 30 * self.speed) % 360

            current_color = hsv_to_rgb(hue, 1.0, 1.0)
            self.set_color_callback(current_color)

            time.sleep(sleep_time)


class GradientEffect(SoftwareEffect):
    def __init__(
        self,
        color1: Color,
        color2: Color,
        set_color_callback: Callable[[Color], None],
        speed: float = 0.2,
        transition: str = "sine",
        update_rate: float = SOFTWARE_EFFECT_UPDATE_RATE,
    ):
        super().__init__()
        self.color1 = color1
        self.color2 = color2
        self.set_color_callback = set_color_callback
        self.speed = speed
        self.transition = transition
        self.update_rate = update_rate

    def _interpolate_color(self, color1: Color, color2: Color, t: float) -> Color:
        def lerp(a: int, b: int, t: float) -> int:
            return int(a + (b - a) * t)

        return Color(
            lerp(color1.R, color2.R, t),
            lerp(color1.G, color2.G, t),
            lerp(color1.B, color2.B, t),
        )

    def _get_transition_value(self, t: float) -> float:
        t = t % 1.0

        match self.transition:
            case "sine":
                return (math.sin(t * math.pi * 2 - math.pi / 2) + 1) / 2
            case "linear":
                return t
            case "ease":
                return 3 * t * t - 2 * t * t * t
            case _:
                return t

    def _run(self):
        start_time = time.time()
        while self._running:
            sleep_time = 1.0 / self.update_rate
            current_time = time.time() - start_time
            progress = (current_time * self.speed) % 1.0

            t = self._get_transition_value(progress)
            current_color = self._interpolate_color(self.color1, self.color2, t)

            self.set_color_callback(current_color)
            time.sleep(sleep_time)


class DualityEffect(SoftwareEffect):
    def __init__(
        self,
        color1: Color,
        color2: Color,
        set_color_callback: Callable[[Color], None],
        speed: float = 0.6,
        hold_time: float = 0.5,
        switch_delay: float = 0.2,
        update_rate: float = SOFTWARE_EFFECT_UPDATE_RATE,
    ):
        super().__init__()
        self.color1 = color1
        self.color2 = color2
        self.set_color_callback = set_color_callback
        self.speed = speed
        self.hold_time = hold_time
        self.switch_delay = switch_delay
        self.update_rate = update_rate
        self._current_color_index = 0

    def _apply_brightness(self, color: Color, brightness: float) -> Color:
        return Color(
            int(color.R * brightness),
            int(color.G * brightness),
            int(color.B * brightness),
        )

    def _pulse_once(self, color: Color) -> None:
        sleep_time = 1.0 / self.update_rate
        state = "up"
        hold_end = 0
        phase = 3 * math.pi / 2

        while self._running and state != "done":
            current_time = time.time()

            if state == "up":
                phase = (phase + self.speed * math.pi * sleep_time) % (2 * math.pi)
                brightness = (math.sin(phase) + 1) / 2
                if brightness > 0.99:
                    state = "hold_high"
                    hold_end = current_time + self.hold_time
                    brightness = 1.0

            elif state == "hold_high":
                brightness = 1.0
                if current_time >= hold_end:
                    state = "down"
                    phase = math.pi / 2

            elif state == "down":
                phase = (phase + self.speed * math.pi * sleep_time) % (2 * math.pi)
                brightness = (math.sin(phase) + 1) / 2
                if brightness < 0.01:
                    state = "hold_low"
                    hold_end = current_time + self.hold_time
                    brightness = 0.0

            elif state == "hold_low":
                brightness = 0.0
                if current_time >= hold_end:
                    state = "done"
                    brightness = 0.0

            current_color = self._apply_brightness(color, brightness)
            self.set_color_callback(current_color)
            time.sleep(sleep_time)

    def _run(self):
        while self._running:
            self._pulse_once(self.color1)

            if not self._running:
                break

            if self.switch_delay > 0:
                time.sleep(self.switch_delay)

            if not self._running:
                break

            self._pulse_once(self.color2)

            if not self._running:
                break

            if self.switch_delay > 0:
                time.sleep(self.switch_delay)


class BatteryEffect(SoftwareEffect):
    def __init__(
        self,
        set_color_callback: Callable[[Color], None],
        update_rate: float = 0.5,
        low_battery_threshold: int = 20,
        mid_battery_threshold: int = 50,
        high_battery_threshold: int = 90,
        low_color: Color = Color(255, 0, 0),
        mid_color: Color = Color(255, 70, 0),
        high_color: Color = Color(0, 0, 255),
        is_charging_color: Color = Color(0, 255, 0),
        base_brightness: int = 100,
    ):
        super().__init__()
        self.set_color_callback = set_color_callback
        self.update_rate = update_rate
        self.low_battery_threshold = low_battery_threshold
        self.mid_battery_threshold = mid_battery_threshold
        self.high_battery_threshold = high_battery_threshold
        self.low_color = low_color
        self.mid_color = mid_color
        self.high_color = high_color
        self.is_charging_color = is_charging_color

        self.base_brightness = max(0, min(100, base_brightness))
        self.sleep_time = 1.0 / self.update_rate
        self.latest_color = Color(0, 0, 0)
        self._breathing_speed = 0.25
        self._breathing_update_rate = SOFTWARE_EFFECT_UPDATE_RATE

    def _get_battery_color(self, percentage: int, is_charging: bool) -> Color:
        if is_charging:
            return self.is_charging_color
        elif percentage < 0:
            return Color(0, 0, 0)
        elif percentage <= self.low_battery_threshold:
            return self.low_color
        elif percentage <= self.mid_battery_threshold:
            return self.mid_color
        elif percentage <= self.high_battery_threshold:
            return self.high_color
        else:
            return self.is_charging_color

    def _apply_brightness(self, color: Color, brightness: float) -> Color:
        return Color(
            int(color.R * brightness),
            int(color.G * brightness),
            int(color.B * brightness),
        )

    def _run(self):
        sleep_time = 1.0 / self.update_rate
        breathing_sleep_time = 1.0 / self._breathing_update_rate

        while self._running:
            percentage, is_charging = get_battery_info()

            color = self._get_battery_color(percentage, is_charging)
            logger.debug(f"Battery color: {color}, base brightness: {self.base_brightness}")

            brightness_factor = self.base_brightness / 100.0

            if is_charging:
                phase = (time.time() * self._breathing_speed * 2 * math.pi) % (2 * math.pi)
                normalized = (math.sin(phase) + 1) / 2
                brightness = (normalized * 0.99 + 0.01) * brightness_factor
            else:
                brightness = brightness_factor

            color = self._apply_brightness(color, brightness)
            logger.debug(f"Battery color (adjusted): {color}")

            if self.latest_color != color:
                self.set_color_callback(color)
                self.latest_color = color

            if is_charging:
                time.sleep(breathing_sleep_time)
            else:
                time.sleep(sleep_time)
