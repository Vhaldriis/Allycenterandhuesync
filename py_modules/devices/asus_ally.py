import os
from typing import Optional

from config import DEFAULT_BRIGHTNESS, logger
from led.asus_led_device_hid import AsusLEDDeviceHID
from utils import Color, RGBMode

from .asus import AsusLEDDevice
from .sysfs_led_mixin import SysfsLEDMixin


class AllyLEDDevice(SysfsLEDMixin, AsusLEDDevice):
    """
    AllyLEDDevice provides control functionalities specific to Ally LED devices,
    including color and mode adjustments, and custom RGB animations.
    """

    SYSFS_LED_PATHS = ["ally", "joystick_rings"]

    def __init__(self):
        super().__init__()
        self._ally_hid_device: AsusLEDDeviceHID | None = None
        self._custom_rgb_capable = False
        self._custom_zone_initialized = False

    def _get_or_create_ally_device(self) -> AsusLEDDeviceHID | None:
        if self._ally_hid_device and self._ally_hid_device.is_ready():
            return self._ally_hid_device

        try:
            device = AsusLEDDeviceHID(
                vid=[self.id_info.vid],
                pid=[self.id_info.pid],
                usage_page=[0xFF31],
                usage=[0x0080],
                num_zones=4,
            )
            if device.is_ready():
                logger.info("Created Ally HID device for custom RGB control")
                self._ally_hid_device = device
                self._custom_rgb_capable = True

                try:
                    from led.asus_led_device_hid import config_rgb
                    device.hid_device.write(config_rgb(
                        boot=device.rgb_boot,
                        charging=device.rgb_charging
                    ))
                    logger.info("Sent initial config_rgb to enable RGB hardware")
                except Exception as e:
                    logger.warning(f"Failed to send initial config_rgb: {e}")

                return device
        except Exception as e:
            logger.error(f"Failed to create Ally HID device: {e}", exc_info=True)

        return None

    def get_device_capabilities(self) -> dict:
        base_caps = super().get_device_capabilities()

        base_caps["custom_rgb"] = True
        base_caps["device_type"] = "rog_ally"

        from config import PRODUCT_NAME
        product_upper = PRODUCT_NAME.upper()

        if "XBOX ALLY" in product_upper:
            base_caps["variant"] = "xbox"
            logger.info("Detected Xbox Ally variant")
        else:
            base_caps["variant"] = "standard"
            logger.info("Detected standard Ally variant")

        return base_caps

    def supports_custom_rgb(self) -> bool:
        return self._get_or_create_ally_device() is not None

    def set_custom_zone_colors(
        self,
        left_colors: list[list[int]],
        right_colors: list[list[int]]
    ) -> bool:
        all_colors = [(r, g, b) for r, g, b in left_colors + right_colors]

        if self._sysfs_led_path and self._set_zone_colors_by_sysfs(all_colors):
            self._custom_zone_initialized = True
            return True

        logger.debug("sysfs not available or failed, using HID interface")
        device = self._get_or_create_ally_device()
        if not device:
            logger.error("Ally HID device not available for custom zone colors")
            return False

        init = not self._custom_zone_initialized
        result = device.set_custom_zone_colors(all_colors, init=init)
        if result:
            self._custom_zone_initialized = True
        else:
            logger.warning("Failed to set zone colors via HID, clearing device cache")
            self._ally_hid_device = None
            self._custom_zone_initialized = False
        return result

    def _set_color_by_sysfs(self, color: Color, brightness: Optional[int] = None) -> bool:
        if not self._sysfs_led_path:
            return False

        try:
            multi_index_path = os.path.join(self._sysfs_led_path, "multi_index")
            if os.path.exists(multi_index_path):
                with open(multi_index_path, "r") as f:
                    multi_index = f.read().strip()
                    count = len(multi_index.split(" "))
                    logger.debug(f"Ally multi_index count: {count}")

                    multi_intensity_path = os.path.join(self._sysfs_led_path, "multi_intensity")
                    with open(multi_intensity_path, "w") as f:
                        if count == 12:
                            colors = f"{color.R} {color.G} {color.B} " * 4
                            f.write(colors.strip())
                        elif count == 4:
                            color_hex = color.hex()
                            f.write(f"0x{color_hex} 0x{color_hex} 0x{color_hex} 0x{color_hex}")

            brightness_path = os.path.join(self._sysfs_led_path, "brightness")
            if os.path.exists(brightness_path):
                if brightness is None:
                    brightness = DEFAULT_BRIGHTNESS * 255 // 100
                with open(brightness_path, "w") as f:
                    f.write(str(brightness))
                logger.debug(f"Set Ally brightness: {brightness}")

            logger.debug(f"Set Ally color via sysfs: RGB({color.R}, {color.G}, {color.B})")
            return True

        except Exception as e:
            logger.warning(f"Ally sysfs set color failed: {e}")
            return False

    def _set_zone_colors_by_sysfs(self, colors: list[tuple[int, int, int]]) -> bool:
        if not self._sysfs_led_path:
            return False

        if len(colors) != 4:
            logger.error(f"Expected 4 colors for Ally zones, got {len(colors)}")
            return False

        try:
            multi_index_path = os.path.join(self._sysfs_led_path, "multi_index")
            if not os.path.exists(multi_index_path):
                return False

            with open(multi_index_path, "r") as f:
                multi_index = f.read().strip()
                count = len(multi_index.split(" "))

                multi_intensity_path = os.path.join(self._sysfs_led_path, "multi_intensity")
                with open(multi_intensity_path, "w") as f:
                    if count == 12:
                        color_str = " ".join([f"{r} {g} {b}" for r, g, b in colors])
                        f.write(color_str)
                        logger.debug(f"Set zone colors via sysfs (decimal): {color_str}")
                    elif count == 4:
                        hex_colors = " ".join([f"0x{r:02x}{g:02x}{b:02x}" for r, g, b in colors])
                        f.write(hex_colors)
                        logger.debug(f"Set zone colors via sysfs (hex): {hex_colors}")
                    else:
                        logger.warning(f"Unexpected multi_index count: {count}")
                        return False

            return True

        except Exception as e:
            logger.error(f"Failed to set zone colors via sysfs: {e}")
            return False

    def _set_solid_color(self, color: Color) -> None:
        if self._set_color_by_sysfs(color):
            return

        logger.debug("Ally sysfs unavailable or failed, using HID fallback")
        super()._set_hardware_color(RGBMode.Solid, color)

    def set_color(
        self,
        mode: RGBMode | None = None,
        color: Color | None = None,
        color2: Color | None = None,
        init: bool = False,
        brightness: int | None = None,
        speed: str | None = None,
        **kwargs,
    ) -> None:
        if not color:
            return
        if mode == RGBMode.Solid:
            self._set_solid_color(color)
        else:
            super().set_color(
                mode=mode,
                color=color,
                color2=color2,
                init=init,
                brightness=brightness,
                speed=speed,
                **kwargs
            )

    def suspend(self, settings: dict = None) -> None:
        pass

    def resume(self, settings: dict = None) -> None:
        logger.info("Resume event: Re-disabling dynamic lighting for Xbox Ally")

        if self._ally_hid_device:
            try:
                result = self._ally_hid_device.re_disable_dynamic_lighting()
                if result:
                    logger.info("Successfully re-disabled dynamic lighting after wakeup")
                else:
                    logger.warning("Failed to re-disable dynamic lighting after wakeup")
            except Exception as e:
                logger.error(f"Error re-disabling dynamic lighting on resume: {e}", exc_info=True)
