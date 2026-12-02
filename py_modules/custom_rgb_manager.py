"""
Custom RGB Manager
Centralized management for custom RGB effects across all device types.
"""

from config import logger
from custom_zone_animator import KeyframeAnimator


class CustomRgbManager:
    DEVICE_ZONES = {
        "msi": 9,
        "ayaneo": 8,
        "rog_ally": 4
    }

    def __init__(self, led_control):
        self.led_control = led_control
        self._software_animator: KeyframeAnimator | None = None

    def validate_config(self, device_type: str, config: dict) -> bool:
        if device_type not in self.DEVICE_ZONES:
            logger.error(f"Unknown device type: {device_type}")
            return False

        expected_zones = self.DEVICE_ZONES[device_type]
        return self._validate_config_internal(config, expected_zones, device_type)

    def _validate_config_internal(self, config: dict, expected_zones: int, device_name: str = "") -> bool:
        try:
            if "speed" not in config or "brightness" not in config or "keyframes" not in config:
                logger.error(f"Missing required fields in {device_name} config")
                return False

            if not isinstance(config["speed"], int) or not 0 <= config["speed"] <= 20:
                logger.error(f"Invalid {device_name} speed: {config['speed']}")
                return False

            if not isinstance(config["brightness"], int) or not 0 <= config["brightness"] <= 100:
                logger.error(f"Invalid {device_name} brightness: {config['brightness']}")
                return False

            keyframes = config["keyframes"]
            if not isinstance(keyframes, list) or not 1 <= len(keyframes) <= 8:
                logger.error(
                    f"Invalid {device_name} keyframes count: "
                    f"{len(keyframes) if isinstance(keyframes, list) else 'not a list'}"
                )
                return False

            for frame_idx, frame in enumerate(keyframes):
                if not isinstance(frame, list) or len(frame) != expected_zones:
                    logger.error(
                        f"{device_name} Frame {frame_idx}: must have {expected_zones} zones, "
                        f"got {len(frame) if isinstance(frame, list) else 'not a list'}"
                    )
                    return False

                for zone_idx, zone in enumerate(frame):
                    if not isinstance(zone, list) or len(zone) != 3:
                        logger.error(
                            f"{device_name} Frame {frame_idx}, Zone {zone_idx}: "
                            f"must be [R,G,B], got {zone}"
                        )
                        return False

                    if not all(isinstance(c, int) and 0 <= c <= 255 for c in zone):
                        logger.error(
                            f"{device_name} Frame {frame_idx}, Zone {zone_idx}: "
                            f"RGB values must be 0-255, got {zone}"
                        )
                        return False

            return True

        except Exception as e:
            logger.error(f"{device_name} config validation error: {e}", exc_info=True)
            return False

    def apply_custom_rgb(self, device_type: str, custom_config: dict) -> bool:
        if not self.validate_config(device_type, custom_config):
            logger.error(f"Invalid {device_type} custom config")
            return False

        if device_type == "rog_ally":
            return self._apply_software_animation(
                custom_config,
                num_zones=4,
                device_name="ROG Ally"
            )
        else:
            logger.error(f"Unknown device type: {device_type}")
            return False

    def _apply_software_animation(self, custom_config: dict, num_zones: int, device_name: str) -> bool:
        try:
            self.stop_all_effects()

            device = self.led_control.device
            if not hasattr(device, 'set_custom_zone_colors'):
                logger.error(f"Device does not support custom zone colors")
                return False

            converted_keyframes = [
                [[int(c) for c in rgb] for rgb in frame]
                for frame in custom_config["keyframes"]
            ]

            def set_zones_callback(left_colors: list[list[int]], right_colors: list[list[int]]) -> None:
                all_colors = left_colors + right_colors
                device.set_custom_zone_colors(all_colors)

            num_left = num_zones // 2
            num_right = num_zones - num_left

            self._software_animator = KeyframeAnimator(
                keyframes=converted_keyframes,
                set_zones_callback=set_zones_callback,
                speed=custom_config["speed"],
                brightness=custom_config["brightness"],
                num_left_zones=num_left,
                num_right_zones=num_right
            )
            self._software_animator.start()

            logger.info(
                f"Started {device_name} custom RGB animation: "
                f"{len(custom_config['keyframes'])} frames, "
                f"speed={custom_config['speed']}, brightness={custom_config['brightness']}"
            )
            return True

        except Exception as e:
            logger.error(f"Failed to apply {device_name} custom RGB: {e}", exc_info=True)
            return False

    def stop_all_effects(self):
        import time
        stopped_any = False

        if self._software_animator and self._software_animator.is_running():
            self._software_animator.stop()

            timeout = 2.0
            start_time = time.time()
            while self._software_animator.is_running():
                if time.time() - start_time > timeout:
                    logger.warning("Software animator stop timeout")
                    break
                time.sleep(0.05)

            logger.info("Stopped software custom RGB animator")
            stopped_any = True

        try:
            device = self.led_control.device
            if hasattr(device, 'stop_effects'):
                device.stop_effects()
                stopped_any = True

            if hasattr(device, '_custom_zone_initialized'):
                device._custom_zone_initialized = False
                logger.debug("Reset custom zone initialization flag")
        except Exception as e:
            logger.debug(f"Error stopping software effects: {e}")

        if stopped_any:
            time.sleep(0.1)
            logger.debug("Stabilization delay completed")

        return stopped_any
