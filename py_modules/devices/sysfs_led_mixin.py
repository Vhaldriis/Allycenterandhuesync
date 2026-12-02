import os
from typing import Optional

from config import LED_PATH, logger
from utils import Color


class SysfsLEDMixin:
    """
    Mixin for sysfs-based LED control
    """

    SYSFS_LED_PATHS: list[str] = []

    def __init__(self):
        super().__init__()
        self._sysfs_led_path: Optional[str] = None

    def _detect_sysfs_led_path(self) -> Optional[str]:
        if os.path.exists(LED_PATH):
            logger.debug(f"Detected sysfs LED path: {LED_PATH}")
            self._sysfs_led_path = LED_PATH
            return self._sysfs_led_path

        if self.SYSFS_LED_PATHS:
            led_base_path = "/sys/class/leds/"
            if os.path.exists(led_base_path):
                try:
                    for led_dir in os.listdir(led_base_path):
                        for keyword in self.SYSFS_LED_PATHS:
                            if keyword.lower() in led_dir.lower():
                                full_path = os.path.join(led_base_path, led_dir)
                                if os.path.exists(os.path.join(full_path, "brightness")) or \
                                   os.path.exists(os.path.join(full_path, "multi_intensity")):
                                    logger.debug(f"Detected sysfs LED path: {full_path}")
                                    self._sysfs_led_path = full_path
                                    return self._sysfs_led_path
                except Exception as e:
                    logger.warning(f"Error searching for sysfs LED paths: {e}")

        logger.debug("No sysfs LED path detected")
        self._sysfs_led_path = None
        return None

    def _set_color_by_sysfs(self, color: Color, brightness: Optional[int] = None) -> bool:
        if not self._sysfs_led_path:
            if not self._detect_sysfs_led_path():
                logger.debug("No sysfs LED path available")
                return False

        try:
            multi_intensity_path = os.path.join(self._sysfs_led_path, "multi_intensity")
            if os.path.exists(multi_intensity_path):
                with open(multi_intensity_path, "w") as f:
                    f.write(f"{color.R} {color.G} {color.B}")
                logger.debug(f"Set color via multi_intensity: RGB({color.R}, {color.G}, {color.B})")

            brightness_path = os.path.join(self._sysfs_led_path, "brightness")
            if os.path.exists(brightness_path):
                if brightness is None:
                    from config import DEFAULT_BRIGHTNESS
                    brightness = DEFAULT_BRIGHTNESS * 255 // 100

                with open(brightness_path, "w") as f:
                    f.write(str(brightness))
                logger.debug(f"Set brightness: {brightness}")

            return True

        except Exception as e:
            logger.warning(f"Failed to set color via sysfs: {e}")
            return False

    def _has_sysfs_support(self) -> bool:
        if self._sysfs_led_path is None:
            self._detect_sysfs_led_path()
        return self._sysfs_led_path is not None

    def _detect_sysfs_multi_zones(self) -> int:
        if not self._sysfs_led_path:
            return 1

        try:
            multi_intensity_zones_path = os.path.join(self._sysfs_led_path, "multi_intensity_zones")
            if os.path.exists(multi_intensity_zones_path):
                with open(multi_intensity_zones_path, "r") as f:
                    values = f.read().strip().split()
                    if values:
                        num_zones = len(values) // 3
                        if num_zones > 0:
                            logger.info(f"Detected {num_zones} LED zones via multi_intensity_zones")
                            return num_zones
        except Exception as e:
            logger.debug(f"Failed to detect multi_intensity_zones: {e}")

        try:
            multi_intensity_path = os.path.join(self._sysfs_led_path, "multi_intensity")
            if os.path.exists(multi_intensity_path):
                logger.debug("Standard multi_intensity detected (single zone)")
                return 1
        except Exception as e:
            logger.debug(f"Failed to detect multi_intensity: {e}")

        logger.debug("No sysfs LED zone detection available")
        return 1

    def _has_sysfs_multi_zone_support(self) -> bool:
        if not self._sysfs_led_path:
            return False

        try:
            multi_intensity_zones_path = os.path.join(self._sysfs_led_path, "multi_intensity_zones")
            if not os.path.exists(multi_intensity_zones_path):
                logger.debug("multi_intensity_zones not found")
                return False

            if not os.access(multi_intensity_zones_path, os.W_OK):
                logger.debug("multi_intensity_zones exists but is not writable")
                return False

            logger.debug("multi_intensity_zones is available")
            return True

        except Exception as e:
            logger.debug(f"Error checking multi_intensity_zones: {e}")
            return False

    def _set_zones_color_by_sysfs(self, zone_colors: list[tuple[int, int, int]]) -> bool:
        if not self._sysfs_led_path:
            logger.debug("No sysfs LED path available")
            return False

        if not self._has_sysfs_multi_zone_support():
            logger.debug("multi_intensity_zones not available, cannot set zone colors")
            return False

        try:
            multi_intensity_zones_path = os.path.join(self._sysfs_led_path, "multi_intensity_zones")

            color_values = []
            for r, g, b in zone_colors:
                r = max(0, min(255, int(r)))
                g = max(0, min(255, int(g)))
                b = max(0, min(255, int(b)))
                color_values.extend([str(r), str(g), str(b)])

            color_string = " ".join(color_values)

            brightness_path = os.path.join(self._sysfs_led_path, "brightness")
            try:
                with open(brightness_path, "w") as f:
                    f.write("255\n")
                    f.flush()
            except Exception as brightness_error:
                logger.warning(f"Failed to set brightness before color write: {brightness_error}")

            try:
                with open(multi_intensity_zones_path, "w") as f:
                    f.write(color_string + "\n")
                    f.flush()
            except Exception as write_error:
                logger.error(f"Failed to write to multi_intensity_zones: {write_error}")
                return False

            logger.debug(f"Successfully set {len(zone_colors)} zone colors via multi_intensity_zones")
            return True

        except OSError as e:
            logger.warning(f"Failed to write to multi_intensity_zones (OSError): {e}")
            return False
        except Exception as e:
            logger.warning(f"Failed to set zone colors via sysfs: {e}")
            return False

    def _set_zone_color_by_sysfs(self, zone_idx: int, color: Color) -> bool:
        logger.debug(f"Per-zone sysfs control not yet implemented (zone {zone_idx})")
        return False
