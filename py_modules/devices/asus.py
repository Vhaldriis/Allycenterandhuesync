import threading
import time

from config import PRODUCT_NAME, logger
from id_info import ID_MAP
from led.asus_led_device_hid import AsusLEDDeviceHID
from utils import Color, RGBMode, RGBModeCapabilities

from .led_device import BaseLEDDevice


class AsusLEDDevice(BaseLEDDevice):
    """
    AsusLEDDevice provides control for Asus devices.
    """

    def __new__(cls):
        if cls is not AsusLEDDevice:
            logger.debug(f"Creating subclass directly: {cls.__name__}")
            return super().__new__(cls)

        from config import PRODUCT_NAME, logger as config_logger
        from id_info import ID_MAP

        logger.debug(f"Factory pattern: checking PRODUCT_NAME='{PRODUCT_NAME}'")

        for product_name, id_info in ID_MAP.items():
            if product_name in PRODUCT_NAME:
                logger.debug(f"Matched product (exact): {product_name}")
                if "Ally" in product_name:
                    logger.info(f"Factory pattern: Detected ROG Ally, returning AllyLEDDevice")
                    from .asus_ally import AllyLEDDevice
                    return super().__new__(AllyLEDDevice)

        product_upper = PRODUCT_NAME.upper()

        ally_keywords = [
            ("ROG XBOX ALLY X", "Xbox Ally X"),
            ("ROG XBOX ALLY", "Xbox Ally"),
            ("ROG ALLY X", "Ally X"),
            ("ROG ALLY", "Ally"),
        ]

        for keyword, description in ally_keywords:
            if keyword in product_upper:
                logger.info(f"Factory pattern: Detected {description} via keyword matching, returning AllyLEDDevice")
                from .asus_ally import AllyLEDDevice
                return super().__new__(AllyLEDDevice)

        logger.debug("Factory pattern: No Ally variant detected, returning base AsusLEDDevice")
        return super().__new__(cls)

    def __init__(self):
        if hasattr(self, '_initialized'):
            return
        self._initialized = True

        super().__init__()
        self._current_real_mode: RGBMode = RGBMode.Disabled
        self._hid_device_cache = None
        self._device_lock = threading.Lock()

        matched = False
        for product_name, id_info in ID_MAP.items():
            if product_name in PRODUCT_NAME:
                self.id_info = id_info
                matched = True
                logger.info(f"Matched device via ID_MAP: {product_name} (VID: 0x{id_info.vid:04X}, PID: 0x{id_info.pid:04X})")
                break

        if not matched:
            product_upper = PRODUCT_NAME.upper()

            keyword_to_idmap = [
                ("ROG XBOX ALLY X", "ROG Xbox Ally X RC73X"),
                ("ROG XBOX ALLY", "ROG Xbox Ally RC73Y"),
                ("ROG ALLY X", "ROG Ally X RC72L"),
                ("ROG ALLY", "ROG Ally RC71L"),
            ]

            for keyword, idmap_key in keyword_to_idmap:
                if keyword in product_upper and idmap_key in ID_MAP:
                    self.id_info = ID_MAP[idmap_key]
                    matched = True
                    logger.info(f"Matched device via keyword '{keyword}' -> {idmap_key} (VID: 0x{self.id_info.vid:04X}, PID: 0x{self.id_info.pid:04X})")
                    break

        if not matched:
            logger.warning(f"No matching device found for PRODUCT_NAME: {PRODUCT_NAME}")

    def _set_solid_color(self, color: Color) -> None:
        self._set_hardware_color(RGBMode.Solid, color)

    def _get_or_create_device(self) -> AsusLEDDeviceHID | None:
        if self._hid_device_cache and self._hid_device_cache.is_ready():
            logger.debug("Using cached HID device")
            return self._hid_device_cache

        if self._hid_device_cache:
            logger.debug("Cached device no longer ready, clearing cache")
        self._hid_device_cache = None

        max_retries = 3
        retry_delay = 0.5
        for retry in range(max_retries):
            if retry > 0:
                logger.info(f"Retry attempt {retry}/{max_retries-1}")
                time.sleep(retry_delay)
                retry_delay *= 2

            device = AsusLEDDeviceHID(
                vid=[self.id_info.vid],
                pid=[self.id_info.pid],
                usage_page=[0xFF31],
                usage=[0x0080],
            )
            if device.is_ready():
                logger.debug("Created and cached new HID device")
                self._hid_device_cache = device
                return device

            logger.debug(f"Device not ready on attempt {retry + 1}")

        logger.warning("Failed to get LED device after all retries")
        return None

    @property
    def hardware_supported_modes(self) -> list:
        return [
            RGBMode.Disabled,
            RGBMode.Solid,
            RGBMode.Pulse,
            RGBMode.Duality,
            RGBMode.Rainbow,
            RGBMode.Spiral,
        ]

    def _set_hardware_color(
        self,
        mode: RGBMode | None = None,
        color: Color | None = None,
        color2: Color | None = None,
        init: bool = False,
        speed: str | None = None,
        **kwargs,
    ) -> None:
        if not color:
            return

        with self._device_lock:
            try:
                ledDevice = self._get_or_create_device()
                if not ledDevice:
                    logger.warning("Failed to get LED device after retries")
                    return

                init = self._current_real_mode != mode or init
                logger.debug(
                    f"set_asus_color: mode={mode} color={color} secondary={color2} init={init} speed={speed}"
                )

                if mode:
                    if init:
                        success = ledDevice.set_led_color(
                            color, RGBMode.Disabled, init=True, global_init=True
                        )
                        if not success:
                            logger.warning("Failed to send init sequence, clearing cache")
                            self._hid_device_cache = None
                            return

                    success = ledDevice.set_led_color(
                        color, mode, init=init, secondary_color=color2,
                        speed=speed or "low", global_init=False
                    )

                    if not success:
                        logger.warning("Failed to set LED color, clearing cache")
                        self._hid_device_cache = None
                        return

                self._current_real_mode = mode or RGBMode.Disabled
            except Exception as e:
                logger.error(e, exc_info=True)
                self._hid_device_cache = None
                raise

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
            RGBMode.Rainbow: RGBModeCapabilities(
                mode=RGBMode.Rainbow,
                color=False,
                color2=False,
                speed=True,
            ),
            RGBMode.Pulse: RGBModeCapabilities(
                mode=RGBMode.Pulse,
                color=True,
                color2=False,
                speed=True,
            ),
            RGBMode.Duality: RGBModeCapabilities(
                mode=RGBMode.Duality,
                color=True,
                color2=True,
                speed=True,
            ),
            RGBMode.Gradient: RGBModeCapabilities(
                mode=RGBMode.Gradient,
                color=True,
                color2=True,
                speed=True,
            ),
            RGBMode.Spiral: RGBModeCapabilities(
                mode=RGBMode.Spiral,
                color=False,
                color2=False,
                speed=True,
            ),
            RGBMode.Battery: RGBModeCapabilities(
                mode=RGBMode.Battery,
                color=False,
                color2=False,
                speed=False,
                brightness=True,
            ),
        }
