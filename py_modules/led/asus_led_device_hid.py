from typing import Sequence

import lib_hid as hid
from config import logger
from lib_hid import HIDException
from utils import Color, RGBMode

from .hhd.hhd_asus_hid import RGB_APPLY, RGB_INIT, RGB_SET, rgb_set, rgb_set_brightness
from .hhd.hhd_hid_base import buf


def config_rgb(boot: bool = False, charging: bool = False) -> bytes:
    """
    Configure when RGB LEDs are enabled on the device.
    """

    val = 0x02

    if boot:
        val += 0x09

    if charging:
        val += 0x04

    return buf(
        [
            0x5A,
            0xD1,
            0x09,
            0x01,
            val,
        ]
    )


class AsusLEDDeviceHID:
    """
    ASUS LED Device Controller via HID
    """

    def __init__(
        self,
        vid: Sequence[int] = [],
        pid: Sequence[int] = [],
        usage_page: Sequence[int] = [],
        usage: Sequence[int] = [],
        interface: int | None = None,
        rgb_boot: bool = False,
        rgb_charging: bool = False,
        disable_dynamic_lighting: bool = True,
        num_zones: int = 4,
    ):
        self._vid = vid
        self._pid = pid
        self._usage_page = usage_page
        self._usage = usage
        self.interface = interface
        self.hid_device = None

        self.rgb_boot = rgb_boot
        self.rgb_charging = rgb_charging
        self.disable_dynamic_lighting = disable_dynamic_lighting
        self._last_rgb_config = None
        self._last_mode = None
        self._dynamic_lighting_disabled = False
        self._num_zones = num_zones

    def _disable_ally_x_dynamic_lighting(self) -> None:
        if not self.disable_dynamic_lighting or self._dynamic_lighting_disabled:
            return

        ALLY_X_PID = 0x1B4C

        if ALLY_X_PID not in self._pid:
            return

        try:
            hid_device_list = hid.enumerate()
            for device in hid_device_list:
                if device["vendor_id"] not in self._vid:
                    continue
                if device["product_id"] != ALLY_X_PID:
                    continue

                application = (device.get("usage_page", 0) << 16) | device.get(
                    "usage", 0
                )
                if application != 0x00590001:
                    logger.debug(
                        f"Skipping non-dynamic-lighting interface: application=0x{application:08X}"
                    )
                    continue

                try:
                    dynled_device = hid.Device(path=device["path"])
                    dynled_device.write(bytes([0x06, 0x01]))
                    dynled_device.close()
                    logger.info(
                        "Disabled Ally X dynamic lighting interface (application 0x00590001)"
                    )
                    self._dynamic_lighting_disabled = True
                    break
                except Exception as e:
                    logger.debug(
                        f"Failed to disable dynamic lighting on {device['path']}: {e}"
                    )
                    continue
        except Exception as e:
            logger.warning(f"Failed to disable Ally X dynamic lighting: {e}")

    def re_disable_dynamic_lighting(self) -> bool:
        if not self.disable_dynamic_lighting:
            return True

        self._dynamic_lighting_disabled = False
        self._disable_ally_x_dynamic_lighting()
        return self._dynamic_lighting_disabled

    def is_ready(self) -> bool:
        if self.hid_device:
            return True

        hid_device_list = hid.enumerate()

        for device in hid_device_list:
            logger.debug(f"device: {device}")
            if device["vendor_id"] not in self._vid:
                continue
            if device["product_id"] not in self._pid:
                continue
            if (
                self.interface is not None
                and device["interface_number"] != self.interface
            ):
                continue
            if (
                device["usage_page"] in self._usage_page
                and device["usage"] in self._usage
            ):
                self.hid_device = hid.Device(path=device["path"])
                self._last_rgb_config = None
                self._last_mode = None
                self._dynamic_lighting_disabled = False
                logger.debug(
                    f"Found device: {device}, \npath: {device['path']}, \ninterface: {device['interface_number']}"
                )
                self._disable_ally_x_dynamic_lighting()
                return True
        return False

    def set_led_color(
        self,
        main_color: Color,
        mode: RGBMode,
        secondary_color: Color | None = None,
        init: bool = False,
        global_init: bool = False,
        speed: str | None = None,
    ) -> bool:
        if not self.is_ready():
            return False

        if mode != self._last_mode:
            init = True
            self._last_mode = mode
            logger.debug(f"Mode changed to {mode}, forcing initialization")

        current_config = (self.rgb_boot, self.rgb_charging)
        if self._last_rgb_config != current_config:
            logger.debug(
                f"Sending config_rgb command: boot={self.rgb_boot}, charging={self.rgb_charging}"
            )
            try:
                self.hid_device.write(config_rgb(self.rgb_boot, self.rgb_charging))
                self._last_rgb_config = current_config
                init = True
            except Exception as e:
                logger.error(f"Failed to send config_rgb command: {e}", exc_info=True)
                return False

        logger.debug(
            f">>>> set_asus_color: mode={mode} color={main_color} secondary={secondary_color} init={init} speed={speed}"
        )

        k_direction = "left"
        k_speed = speed or "low"
        k_brightness = "medium"

        if mode == RGBMode.Disabled:
            msg = rgb_set(
                "all",
                "disabled",
                k_direction,
                k_speed,
                0,
                0,
                0,
                0,
                0,
                0,
            )

        elif mode == RGBMode.Solid:
            msg = rgb_set(
                "all",
                "solid",
                k_direction,
                k_speed,
                main_color.R,
                main_color.G,
                main_color.B,
                0,
                0,
                0,
            )

        elif mode == RGBMode.Rainbow:
            msg = rgb_set(
                "all",
                "rainbow",
                k_direction,
                k_speed,
                main_color.R,
                main_color.G,
                main_color.B,
                0,
                0,
                0,
            )

        elif mode == RGBMode.Pulse:
            msg = rgb_set(
                "all",
                "pulse",
                k_direction,
                k_speed,
                main_color.R,
                main_color.G,
                main_color.B,
                0,
                0,
                0,
            )

        elif mode == RGBMode.Duality:
            msg = rgb_set(
                "all",
                "duality",
                k_direction,
                k_speed,
                main_color.R,
                main_color.G,
                main_color.B,
                secondary_color.R if secondary_color else 0,
                secondary_color.G if secondary_color else 0,
                secondary_color.B if secondary_color else 0,
            )

        elif mode == RGBMode.Spiral:
            msg = rgb_set(
                "all",
                "spiral",
                k_direction,
                k_speed,
                0,
                0,
                0,
                0,
                0,
                0,
            )

        else:
            return False

        msg = [
            rgb_set_brightness(k_brightness),
            *msg,
        ]

        if init:
            msg = [
                *msg,
                RGB_SET,
                RGB_APPLY,
            ]
        if global_init:
            msg = [
                *RGB_INIT,
                *msg,
            ]

        if self.hid_device is None:
            return False

        try:
            for m in msg:
                self.hid_device.write(m)
            return True
        except HIDException as e:
            logger.error(f"HID device error, clearing device cache: {e}", exc_info=True)
            self.hid_device = None
            self._last_rgb_config = None
            self._last_mode = None
            self._dynamic_lighting_disabled = False
            return False
        except Exception as e:
            logger.error(f"Failed to write to device: {e}", exc_info=True)
            return False

    def set_custom_zone_colors(
        self, colors: list[tuple[int, int, int]], init: bool = False
    ) -> bool:
        if not self.is_ready():
            logger.error("Device not ready for set_custom_zone_colors")
            return False

        if len(colors) != self._num_zones:
            logger.error(f"Expected {self._num_zones} colors, got {len(colors)}")
            return False

        current_config = (self.rgb_boot, self.rgb_charging)
        if self._last_rgb_config != current_config:
            logger.debug(
                f"Sending config_rgb command: boot={self.rgb_boot}, charging={self.rgb_charging}"
            )
            try:
                self.hid_device.write(config_rgb(self.rgb_boot, self.rgb_charging))
                self._last_rgb_config = current_config
                init = True
            except Exception as e:
                logger.error(f"Failed to send config_rgb command: {e}", exc_info=True)
                return False

        try:
            zones = ["left_left", "left_right", "right_left", "right_right"]

            commands = []

            if init:
                commands.append(rgb_set_brightness("high"))

            for zone, (r, g, b) in zip(zones, colors):
                commands.extend(rgb_set(zone, "solid", "left", "low", r, g, b, 0, 0, 0))

            if init:
                commands.extend([RGB_SET, RGB_APPLY])

            for cmd in commands:
                self.hid_device.write(cmd)

            logger.debug(f"Set custom zone colors: {colors} (init={init})")
            return True

        except HIDException as e:
            logger.error(
                f"HID device error in set_custom_zone_colors, clearing device cache: {e}",
                exc_info=True,
            )
            self.hid_device = None
            self._last_rgb_config = None
            self._last_mode = None
            self._dynamic_lighting_disabled = False
            return False
        except Exception as e:
            logger.error(f"Failed to set custom zone colors: {e}", exc_info=True)
            return False
