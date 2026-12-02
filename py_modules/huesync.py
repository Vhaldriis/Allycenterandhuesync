import os

from config import (
    IS_ALLY_LED_SUPPORTED,
    IS_LED_SUPPORTED,
    LED_SUSPEND_MODE_PATH,
    PRODUCT_NAME,
    SYS_VENDOR,
    USE_SYSFS_SUSPEND_MODE,
    logger,
)
from devices.asus import AsusLEDDevice
from devices.asus_ally import AllyLEDDevice
from devices.led_device import LEDDevice
from utils import Color, RGBMode, RGBModeCapabilities


class LedControl:
    """
    LedControl is responsible for managing LED device operations such as setting color, mode, and suspend mode.
    """

    def __init__(self):
        self.device = self._get_device()

    def _get_device(self) -> LEDDevice:
        logger.info(f"SYS_VENDOR: {SYS_VENDOR}")
        logger.info(f"PRODUCT_NAME: {PRODUCT_NAME}")
        logger.info(f"IS_LED_SUPPORTED: {IS_LED_SUPPORTED}")
        logger.info(f"IS_ALLY_LED_SUPPORTED: {IS_ALLY_LED_SUPPORTED}")

        if SYS_VENDOR == "ASUSTeK COMPUTER INC.":
            logger.info("Using Asus LED device (SYS_VENDOR)")
            return AsusLEDDevice()

        if IS_ALLY_LED_SUPPORTED:
            logger.info("Using Ally LED device (IS_ALLY_LED_SUPPORTED - sysfs fallback)")
            return AllyLEDDevice()

        if SYS_VENDOR == "AYANEO" or SYS_VENDOR == "Mysten Labs, Inc.":
            logger.info(f"Using AyaNeo LED device (SYS_VENDOR: {SYS_VENDOR})")
            raise ValueError("AyaNeo device not included in this merge")

        if SYS_VENDOR == "Micro-Star International Co., Ltd.":
            logger.info("Using MSI LED device (SYS_VENDOR)")
            raise ValueError("MSI device not included in this merge")

        if IS_LED_SUPPORTED:
            logger.info("Using generic LED device (IS_LED_SUPPORTED)")
            raise ValueError("Generic device not included in this merge")

        logger.error("Unsupported device: no LED support detected")
        raise ValueError("Unsupported device")

    def set_color(
        self,
        mode: RGBMode | None = None,
        color: Color | None = None,
        color2: Color | None = None,
        zone_colors: dict | None = None,
        zone_enabled: dict | None = None,
        init: bool = False,
        brightness: int | None = None,
        speed: str | None = None,
        brightness_level: str | None = None,
        persist: bool = True,
    ) -> None:
        self.device.set_color(
            mode or RGBMode.Solid,
            color,
            color2,
            zone_colors=zone_colors,
            zone_enabled=zone_enabled,
            init=init,
            brightness=brightness,
            speed=speed,
            brightness_level=brightness_level,
            persist=persist,
        )

    def get_suspend_mode(self) -> str | None:
        if USE_SYSFS_SUSPEND_MODE and IS_LED_SUPPORTED and os.path.exists(LED_SUSPEND_MODE_PATH):
            try:
                with open(LED_SUSPEND_MODE_PATH, "r") as f:
                    content = f.read().strip()
                    mode = content.split("[")[1].split("]")[0]
                    logger.debug(f"Read suspend mode from sysfs: '{mode}' (raw: '{content}')")
                    return mode
            except Exception as e:
                logger.warning(f"Failed to read suspend mode from sysfs: {e}, falling back to device method")

        try:
            mode = self.device.get_suspend_mode()
            logger.debug(f"Read suspend mode from device method ({self.device.__class__.__name__}): '{mode}'")
            return mode
        except Exception as e:
            logger.debug(f"Device does not support suspend mode: {e}")
            return ""

    def set_suspend_mode(self, mode: str) -> None:
        if not mode or mode.strip() == "":
            logger.warning("Attempted to set empty suspend mode, ignoring")
            return

        if USE_SYSFS_SUSPEND_MODE and IS_LED_SUPPORTED and os.path.exists(LED_SUSPEND_MODE_PATH):
            try:
                with open(LED_SUSPEND_MODE_PATH, "w") as f:
                    f.write(f"{mode}")
                logger.info(f"Suspend mode set to '{mode}' via sysfs")
                return
            except Exception as e:
                logger.warning(f"Failed to set suspend mode via sysfs: {e}, falling back to device method")

        try:
            self.device.set_suspend_mode(mode)
            logger.info(f"Suspend mode set to '{mode}' via device method")
        except Exception as e:
            logger.error(f"Failed to set suspend mode via device method: {e}", exc_info=True)

    def suspend(self, settings: dict = None) -> None:
        self.device.suspend(settings)

    def resume(self, settings: dict = None) -> None:
        self.device.resume(settings)

    def get_mode_capabilities(self) -> dict:
        return self.device.get_mode_capabilities()

    def get_device_capabilities(self) -> dict:
        base_caps = self.device.get_device_capabilities()

        device_class_name = self.device.__class__.__name__
        logger.debug(f"Device class name: {device_class_name}")
        logger.debug(f"Device capabilities from device: {base_caps}")

        if "device_type" not in base_caps:
            if "MsiLEDDevice" in device_class_name:
                base_caps["device_type"] = "msi"
            elif "AyaNeoLEDDevice" in device_class_name:
                base_caps["device_type"] = "ayaneo"
            elif "AllyLEDDevice" in device_class_name:
                base_caps["device_type"] = "rog_ally"
            else:
                base_caps["device_type"] = "generic"

        logger.info(f"Final device capabilities: device_type='{base_caps.get('device_type')}', custom_rgb={base_caps.get('custom_rgb', False)}")

        if "power_led" not in base_caps:
            base_caps["power_led"] = (
                hasattr(self.device, 'set_power_light') and
                hasattr(self.device, 'get_power_light') and
                getattr(self.device, '_power_led_available', False)
            )

        if hasattr(self.device, 'get_led_capabilities'):
            led_caps = self.device.get_led_capabilities()
            base_caps["led_capabilities"] = led_caps
            logger.debug(f"LED control capabilities: {led_caps}")

        return base_caps

    def set_power_light(self, enabled: bool) -> bool:
        if hasattr(self.device, 'set_power_light'):
            try:
                return self.device.set_power_light(enabled)
            except Exception as e:
                logger.error(f"Failed to set power light: {e}", exc_info=True)
                return False
        else:
            logger.debug("Power LED control not supported on this device")
            return False

    def get_power_light(self) -> bool | None:
        if hasattr(self.device, 'get_power_light'):
            try:
                return self.device.get_power_light()
            except Exception as e:
                logger.error(f"Failed to get power light: {e}", exc_info=True)
                return None
        else:
            logger.debug("Power LED control not supported on this device")
            return None

    def stop_all_effects(self):
        self.device.stop_effects()
