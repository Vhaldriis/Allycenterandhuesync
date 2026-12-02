"""
Ally Center - Decky Loader Plugin Backend
ROG Ally hardware control and system management

2025 Keith Baker / Pixel Addict Games
Licensed under MIT

RGB lighting powered by HueSync (honjow) - BSD-3-Clause license.
See LICENSE and py_modules/ for third-party notices.
"""

import os
import sys
import json
import subprocess
import asyncio
import threading
import time
import math
from pathlib import Path

import decky

# Make local py_modules importable (HueSync backend code)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "py_modules"))

# Hardware paths - these are specific to the ROG Ally running SteamOS
BATTERY_PATH = "/sys/class/power_supply/BAT0"
BACKLIGHT_PATH = "/sys/class/backlight/amdgpu_bl0"
DMI_PATH = "/sys/class/dmi/id"
ASUS_WMI_PATH = "/sys/devices/platform/asus-nb-wmi"
FAN_CURVE_PATH = "/sys/devices/platform/asus-nb-wmi/fan_curve_enable"
PWM_PATH = "/sys/devices/platform/asus-nb-wmi/hwmon"
RYZENADJ_PATH = "/usr/bin/ryzenadj"
ALLY_CONTROLLER_PATH = "/sys/devices/platform/asus-nb-wmi"

# Preset power profiles with sensible defaults for the Z1 Extreme
PERFORMANCE_PROFILES = {
    "download": {
        "name": "Download",
        "tdp": 5,
        "gpu_clock": 800,
        "fan_curve": "quiet",
        "description": "Minimum power for downloads"
    },
    "silent": {
        "name": "Silent",
        "tdp": 15,
        "gpu_clock": 1200,
        "fan_curve": "quiet",
        "description": "Low power, minimal fan noise"
    },
    "performance": {
        "name": "Performance", 
        "tdp": 25,
        "gpu_clock": 2200,
        "fan_curve": "balanced",
        "description": "Balanced performance and thermals"
    },
    "turbo": {
        "name": "Turbo",
        "tdp": 30,
        "gpu_clock": 2700,
        "fan_curve": "performance",
        "description": "Maximum performance"
    }
}


class Plugin:
    settings_path: str = None
    settings: dict = {}
    screen_off: bool = False
    rgb_was_enabled: bool = False
    _led_control = None
    _custom_rgb_manager = None
    effect_thread: threading.Thread = None
    effect_running: bool = False
    
    async def _main(self):
        """Main entry point for the plugin"""
        self.settings_path = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json")
        await self.load_settings()
        self._ensure_led_control()
        decky.logger.info("Ally Center initialized")

    async def _unload(self):
        """Cleanup when plugin is unloaded"""
        # Stop any running LED effect
        try:
            await self.stop_all_led_effects()
        except Exception as e:
            decky.logger.debug(f"Error stopping LED effects on unload: {e}")
        # Restore screen if it was off
        if self.screen_off:
            await self.set_screen_state(True)
        decky.logger.info("Ally Center unloaded")

    async def _migration(self):
        """Handle plugin migrations"""
        pass

    async def load_settings(self):
        try:
            if os.path.exists(self.settings_path):
                with open(self.settings_path, 'r') as f:
                    self.settings = json.load(f)
            else:
                self.settings = {
                    "current_profile": "performance",
                    "rgb_enabled": True,
                    "rgb_color": "#FF0000",
                    "rgb_brightness": 100,
                    "rgb_effect": "static",
                    "rgb_speed": "medium",
                    "charge_limit": 100
                }
                await self.save_settings()
        except Exception as e:
            decky.logger.error(f"Failed to load settings: {e}")
            self.settings = {}
        return self.settings

    async def save_settings(self):
        try:
            os.makedirs(os.path.dirname(self.settings_path), exist_ok=True)
            with open(self.settings_path, 'w') as f:
                json.dump(self.settings, f, indent=2)
        except Exception as e:
            decky.logger.error(f"Failed to save settings: {e}")

    async def get_settings(self) -> dict:
        return self.settings

    async def update_setting(self, key: str, value) -> bool:
        self.settings[key] = value
        await self.save_settings()
        return True

    async def get_device_info(self) -> dict:
        info = {
            "model": "Unknown",
            "bios_version": "Unknown",
            "serial": "Unknown",
            "cpu": "Unknown",
            "gpu": "Unknown",
            "kernel": "Unknown",
            "memory_total": "Unknown"
        }
        
        try:
            # Read DMI info
            dmi_files = {
                "model": "product_name",
                "bios_version": "bios_version",
                "serial": "product_serial"
            }
            
            for key, filename in dmi_files.items():
                filepath = os.path.join(DMI_PATH, filename)
                if os.path.exists(filepath):
                    with open(filepath, 'r') as f:
                        info[key] = f.read().strip()
            
            # Get CPU info
            if os.path.exists("/proc/cpuinfo"):
                with open("/proc/cpuinfo", 'r') as f:
                    for line in f:
                        if line.startswith("model name"):
                            info["cpu"] = line.split(":")[1].strip()
                            break
            
            # Get kernel version
            result = subprocess.run(["uname", "-r"], capture_output=True, text=True)
            if result.returncode == 0:
                info["kernel"] = result.stdout.strip()
            
            # Get memory info
            if os.path.exists("/proc/meminfo"):
                with open("/proc/meminfo", 'r') as f:
                    for line in f:
                        if line.startswith("MemTotal"):
                            mem_kb = int(line.split()[1])
                            info["memory_total"] = f"{mem_kb // 1024 // 1024} GB"
                            break
            
            # GPU info (AMD APU)
            info["gpu"] = "AMD Radeon 780M" if "Z1" in info.get("cpu", "") else "AMD Radeon Graphics"
            
        except Exception as e:
            decky.logger.error(f"Failed to get device info: {e}")
        
        return info

    async def get_battery_info(self) -> dict:
        battery = {
            "present": False,
            "status": "Unknown",
            "capacity": 0,
            "health": 100,
            "cycle_count": 0,
            "voltage": 0,
            "current": 0,
            "temperature": 0,
            "design_capacity": 0,
            "full_capacity": 0,
            "charge_limit": self.settings.get("charge_limit", 100),
            "time_to_empty": "Unknown",
            "time_to_full": "Unknown"
        }
        
        try:
            if not os.path.exists(BATTERY_PATH):
                return battery
            
            battery["present"] = True
            
            # Read battery files
            battery_files = {
                "status": "status",
                "capacity": "capacity",
                "cycle_count": "cycle_count",
                "voltage_now": "voltage_now",
                "current_now": "current_now",
                "energy_full_design": "energy_full_design",
                "energy_full": "energy_full"
            }
            
            for key, filename in battery_files.items():
                filepath = os.path.join(BATTERY_PATH, filename)
                if os.path.exists(filepath):
                    with open(filepath, 'r') as f:
                        value = f.read().strip()
                        if key == "status":
                            battery["status"] = value
                        elif key == "capacity":
                            battery["capacity"] = int(value)
                        elif key == "cycle_count":
                            battery["cycle_count"] = int(value)
                        elif key == "voltage_now":
                            battery["voltage"] = int(value) / 1000000  # Convert to V
                        elif key == "current_now":
                            battery["current"] = int(value) / 1000000  # Convert to A
                        elif key == "energy_full_design":
                            battery["design_capacity"] = int(value) / 1000000  # Convert to Wh
                        elif key == "energy_full":
                            battery["full_capacity"] = int(value) / 1000000  # Convert to Wh
            
            # Calculate health percentage
            if battery["design_capacity"] > 0:
                battery["health"] = round((battery["full_capacity"] / battery["design_capacity"]) * 100, 1)
            
            # Try to get temperature from ACPI
            temp_path = os.path.join(BATTERY_PATH, "temp")
            if os.path.exists(temp_path):
                with open(temp_path, 'r') as f:
                    battery["temperature"] = int(f.read().strip()) / 10  # Convert to Celsius
            
        except Exception as e:
            decky.logger.error(f"Failed to get battery info: {e}")
        
        return battery

    async def set_charge_limit(self, limit: int) -> bool:
        try:
            limit = max(60, min(100, limit))  # Clamp between 60-100%
            
            # Try ASUS WMI charge limit
            charge_limit_path = os.path.join(ASUS_WMI_PATH, "charge_control_end_threshold")
            if os.path.exists(charge_limit_path):
                with open(charge_limit_path, 'w') as f:
                    f.write(str(limit))
                
                self.settings["charge_limit"] = limit
                await self.save_settings()
                decky.logger.info(f"Set charge limit to {limit}%")
                return True
            else:
                decky.logger.warning("Charge limit control not available")
                return False
                
        except Exception as e:
            decky.logger.error(f"Failed to set charge limit: {e}")
            return False

    # ===== HueSync RGB integration =====
    # Replaces the old janky sysfs-only RGB backend with HueSync's
    # sysfs + HID dual-path backend (fixes wrong zone mapping on Xbox Ally X).

    def _ensure_led_control(self):
        """Lazy-initialize HueSync LedControl and CustomRgbManager."""
        if self._led_control is not None:
            return self._led_control
        try:
            from py_modules.huesync import LedControl
            from py_modules.custom_rgb_manager import CustomRgbManager
            self._led_control = LedControl()
            self._custom_rgb_manager = CustomRgbManager(self._led_control)
            decky.logger.info("HueSync LedControl initialized")
        except Exception as e:
            decky.logger.error(f"Failed to initialize HueSync LedControl: {e}")
            self._led_control = None
            self._custom_rgb_manager = None
        return self._led_control

    async def _apply_rgb_settings(self):
        """Apply current RGB settings to hardware via HueSync backend."""
        led_control = self._ensure_led_control()
        if led_control is None:
            decky.logger.warning("RGB backend unavailable")
            return

        try:
            from py_modules.utils import Color, RGBMode

            enabled = self.settings.get("rgb_enabled", True)
            color_hex = self.settings.get("rgb_color", "#FF0000")
            brightness = self.settings.get("rgb_brightness", 100)
            effect = self.settings.get("rgb_effect", "static")
            speed = self.settings.get("rgb_speed", "medium")

            if not enabled or effect == "off":
                led_control.device.stop_effects()
                led_control.set_color(
                    RGBMode.Disabled,
                    Color(0, 0, 0),
                    init=True,
                    brightness=0,
                )
                decky.logger.info("RGB disabled")
                return

            color = Color.from_hex(color_hex)

            mode_map = {
                "static": RGBMode.Solid,
                "pulse": RGBMode.Pulse,
                "spectrum": RGBMode.Rainbow,
                "wave": RGBMode.Rainbow,
                "flash": RGBMode.Pulse,
                "battery": RGBMode.Battery,
            }
            mode = mode_map.get(effect, RGBMode.Solid)

            led_control.set_color(
                mode,
                color,
                brightness=brightness,
                speed=speed,
                init=True,
            )
            decky.logger.info(f"Applied RGB: mode={mode.value} color={color_hex} brightness={brightness}% speed={speed}")
        except Exception as e:
            decky.logger.error(f"Failed to apply RGB settings: {e}")

    async def _apply_rgb_settings_sync_wrap(self):
        """Wrapper so async callers can invoke the blocking HueSync apply."""
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self._apply_rgb_settings)

    async def get_rgb_state(self) -> dict:
        led_control = self._ensure_led_control()
        available = led_control is not None
        caps = {}
        if led_control is not None:
            try:
                caps = led_control.get_device_capabilities()
            except Exception as e:
                decky.logger.debug(f"Failed to get LED capabilities: {e}")

        return {
            "enabled": self.settings.get("rgb_enabled", True),
            "color": self.settings.get("rgb_color", "#FF0000"),
            "brightness": self.settings.get("rgb_brightness", 100),
            "effect": self.settings.get("rgb_effect", "static"),
            "speed": self.settings.get("rgb_speed", "medium"),
            "available": available,
            "capabilities": caps,
        }

    async def set_rgb_color(self, color: str) -> bool:
        try:
            self.settings["rgb_color"] = color
            await self.save_settings()
            await self._apply_rgb_settings_sync_wrap()
            return True
        except Exception as e:
            decky.logger.error(f"Failed to set RGB color: {e}")
            return False

    async def set_rgb_brightness(self, brightness: int) -> bool:
        try:
            brightness = max(0, min(100, brightness))
            self.settings["rgb_brightness"] = brightness
            await self.save_settings()
            await self._apply_rgb_settings_sync_wrap()
            return True
        except Exception as e:
            decky.logger.error(f"Failed to set RGB brightness: {e}")
            return False

    async def set_rgb_speed(self, speed: str | int) -> bool:
        try:
            if isinstance(speed, int):
                # Map legacy 10-100 numeric speed to low/medium/high
                if speed <= 33:
                    speed = "low"
                elif speed <= 66:
                    speed = "medium"
                else:
                    speed = "high"
            if speed not in ("low", "medium", "high"):
                speed = "medium"
            self.settings["rgb_speed"] = speed
            await self.save_settings()
            effect = self.settings.get("rgb_effect", "static")
            if effect not in ("static", "off"):
                await self._apply_rgb_settings_sync_wrap()
            decky.logger.info(f"Set RGB speed to {speed}")
            return True
        except Exception as e:
            decky.logger.error(f"Failed to set RGB speed: {e}")
            return False

    async def set_rgb_effect(self, effect: str) -> bool:
        try:
            self.settings["rgb_effect"] = effect
            self.settings["rgb_enabled"] = effect != "off"
            await self.save_settings()
            await self._apply_rgb_settings_sync_wrap()
            return True
        except Exception as e:
            decky.logger.error(f"Failed to set RGB effect: {e}")
            return False

    async def set_rgb_enabled(self, enabled: bool) -> bool:
        try:
            self.settings["rgb_enabled"] = enabled
            await self.save_settings()
            await self._apply_rgb_settings_sync_wrap()
            # When RGB is disabled, enable MCU powersave to stop charging LED blink
            await self._set_mcu_powersave(not enabled)
            return True
        except Exception as e:
            decky.logger.error(f"Failed to toggle RGB: {e}")
            return False

    async def set_custom_rgb(self, device_type: str, custom_config: dict) -> bool:
        """Apply a custom RGB keyframe config (HueSync software animation)."""
        led_control = self._ensure_led_control()
        if led_control is None:
            decky.logger.warning("RGB backend unavailable for custom RGB")
            return False
        try:
            from py_modules.custom_rgb_manager import CustomRgbManager
            manager = CustomRgbManager(led_control)
            return manager.apply_custom_rgb(device_type, custom_config)
        except Exception as e:
            decky.logger.error(f"Failed to apply custom RGB: {e}")
            return False

    async def stop_all_led_effects(self) -> bool:
        led_control = self._ensure_led_control()
        if led_control is None:
            return False
        try:
            led_control.stop_all_effects()
            return True
        except Exception as e:
            decky.logger.error(f"Failed to stop LED effects: {e}")
            return False

    async def _set_mcu_powersave(self, enabled: bool) -> bool:
        """Enable/disable MCU powersave mode to control charging LED blink during sleep"""
        try:
            mcu_path = os.path.join(ASUS_WMI_PATH, "mcu_powersave")
            if os.path.exists(mcu_path):
                value = "1" if enabled else "0"
                with open(mcu_path, 'w') as f:
                    f.write(value)
                decky.logger.info(f"MCU powersave {'enabled' if enabled else 'disabled'}")
                return True
            else:
                decky.logger.warning("MCU powersave not available")
                return False
        except PermissionError:
            decky.logger.warning("Permission denied setting MCU powersave")
            return False
        except Exception as e:
            decky.logger.error(f"Failed to set MCU powersave: {e}")
            return False

    def _command_exists(self, cmd: str) -> bool:
        return subprocess.run(
            ["which", cmd], 
            capture_output=True
        ).returncode == 0

    async def get_performance_profiles(self) -> dict:
        return {
            "profiles": PERFORMANCE_PROFILES,
            "current": self.settings.get("current_profile", "performance")
        }

    async def set_performance_profile(self, profile_id: str) -> bool:
        try:
            if profile_id not in PERFORMANCE_PROFILES:
                decky.logger.error(f"Unknown profile: {profile_id}")
                return False
            
            profile = PERFORMANCE_PROFILES[profile_id]
            tdp = profile["tdp"]
            fan_curve = profile.get("fan_curve", "balanced")
            
            await self.set_tdp(tdp)
            await self.set_fan_mode(fan_curve)
            
            self.settings["current_profile"] = profile_id
            self.settings["tdp_override"] = False
            await self.save_settings()
            
            decky.logger.info(f"Applied profile: {profile['name']} ({tdp}W, fan={fan_curve})")
            return True
            
        except Exception as e:
            decky.logger.error(f"Failed to set performance profile: {e}")
            return False

    async def get_current_tdp(self) -> dict:
        result = {
            "tdp": 0,
            "gpu_clock": 0,
            "cpu_temp": 0,
            "gpu_temp": 0
        }
        
        try:
            # Try to read from hwmon
            hwmon_base = "/sys/class/hwmon"
            if os.path.exists(hwmon_base):
                for hwmon in os.listdir(hwmon_base):
                    hwmon_path = os.path.join(hwmon_base, hwmon)
                    name_path = os.path.join(hwmon_path, "name")
                    
                    if os.path.exists(name_path):
                        with open(name_path, 'r') as f:
                            name = f.read().strip()
                        
                        # AMD CPU/APU temps
                        if name in ["k10temp", "zenpower"]:
                            temp_path = os.path.join(hwmon_path, "temp1_input")
                            if os.path.exists(temp_path):
                                with open(temp_path, 'r') as f:
                                    result["cpu_temp"] = int(f.read().strip()) / 1000
                        
                        # AMD GPU temps
                        if name == "amdgpu":
                            temp_path = os.path.join(hwmon_path, "temp1_input")
                            if os.path.exists(temp_path):
                                with open(temp_path, 'r') as f:
                                    result["gpu_temp"] = int(f.read().strip()) / 1000
                            
                            # GPU clock
                            freq_path = os.path.join(hwmon_path, "freq1_input")
                            if os.path.exists(freq_path):
                                with open(freq_path, 'r') as f:
                                    result["gpu_clock"] = int(f.read().strip()) / 1000000  # MHz
            
        except Exception as e:
            decky.logger.error(f"Failed to get TDP info: {e}")
        
        return result

    async def get_screen_state(self) -> dict:
        return {
            "screen_off": self.screen_off,
            "brightness": await self._get_brightness()
        }

    async def _get_brightness(self) -> int:
        try:
            # Find the backlight device
            if os.path.exists(BACKLIGHT_PATH):
                for device in os.listdir(BACKLIGHT_PATH):
                    device_path = os.path.join(BACKLIGHT_PATH, device)
                    brightness_path = os.path.join(device_path, "brightness")
                    max_path = os.path.join(device_path, "max_brightness")
                    
                    if os.path.exists(brightness_path) and os.path.exists(max_path):
                        with open(brightness_path, 'r') as f:
                            current = int(f.read().strip())
                        with open(max_path, 'r') as f:
                            maximum = int(f.read().strip())
                        
                        return int((current / maximum) * 100)
        except Exception as e:
            decky.logger.error(f"Failed to get brightness: {e}")
        
        return 100

    async def set_screen_state(self, on: bool) -> bool:
        try:
            brightness_file = os.path.join(BACKLIGHT_PATH, "brightness")
            max_file = os.path.join(BACKLIGHT_PATH, "max_brightness")
            
            if not os.path.exists(brightness_file):
                decky.logger.error(f"Backlight device not found at {brightness_file}")
                return False
            
            if on:
                # Restore brightness to saved value
                with open(max_file, 'r') as f:
                    max_brightness = int(f.read().strip())
                restore_value = self.settings.get("saved_brightness", max_brightness // 2)
                with open(brightness_file, 'w') as f:
                    f.write(str(restore_value))
                decky.logger.info(f"Screen restored to brightness {restore_value}")
                
                # Restore previous performance profile
                saved_profile = self.settings.get("saved_profile", "performance")
                await self.set_performance_profile(saved_profile)
                
                # Restore RGB if it was on before Download Mode
                if self.rgb_was_enabled:
                    await self.set_rgb_enabled(True)
                
                # Disable MCU powersave when exiting download mode (restore normal LED behavior)
                await self._set_mcu_powersave(False)
                
                self.screen_off = False
            else:
                # Save current brightness before turning off
                with open(brightness_file, 'r') as f:
                    current = int(f.read().strip())
                if current > 100:  # Only save if brightness is meaningful
                    self.settings["saved_brightness"] = current
                self.settings["saved_profile"] = self.settings.get("current_profile", "performance")
                await self.save_settings()
                decky.logger.info(f"Saved brightness: {current}, profile: {self.settings['saved_profile']}")
                
                # Remember RGB state and turn it off during download mode
                try:
                    rgb_state = await self.get_rgb_state()
                    self.rgb_was_enabled = rgb_state.get("enabled", False)
                except Exception:
                    self.rgb_was_enabled = False
                await self.set_rgb_enabled(False)
                
                # Set brightness to minimum
                with open(brightness_file, 'w') as f:
                    f.write("0")
                decky.logger.info("Screen brightness set to 0")
                
                # Set to download/5W profile
                await self.set_performance_profile("download")
                
                # Enable MCU powersave to disable charging LED blink during download mode
                await self._set_mcu_powersave(True)
                
                self.screen_off = True
            
            return True
            
        except Exception as e:
            decky.logger.error(f"Failed to set screen state: {e}")
            return False

    async def toggle_screen(self) -> bool:
        return await self.set_screen_state(self.screen_off)

    def _find_throttle_thermal_policy(self) -> str:
        """Find the throttle_thermal_policy sysfs path"""
        # Check direct path first
        direct_path = os.path.join(ASUS_WMI_PATH, "throttle_thermal_policy")
        if os.path.exists(direct_path):
            return direct_path
        
        # Check under hwmon
        hwmon_path = os.path.join(ASUS_WMI_PATH, "hwmon")
        if os.path.exists(hwmon_path):
            for hwmon in os.listdir(hwmon_path):
                policy_path = os.path.join(hwmon_path, hwmon, "throttle_thermal_policy")
                if os.path.exists(policy_path):
                    return policy_path
        
        # Check /sys/class/hwmon for asus-nb-wmi device
        hwmon_base = "/sys/class/hwmon"
        if os.path.exists(hwmon_base):
            for hwmon in os.listdir(hwmon_base):
                hwmon_dir = os.path.join(hwmon_base, hwmon)
                name_path = os.path.join(hwmon_dir, "name")
                if os.path.exists(name_path):
                    try:
                        with open(name_path, 'r') as f:
                            if "asus" in f.read().strip().lower():
                                policy_path = os.path.join(hwmon_dir, "throttle_thermal_policy")
                                if os.path.exists(policy_path):
                                    return policy_path
                    except:
                        pass
        
        return ""

    async def get_fan_info(self) -> dict:
        result = {
            "mode": self.settings.get("fan_mode", "auto"),
            "speed": 0,
            "available": False,
            "policy_path": "",
            "current_policy": -1
        }
        
        try:
            # Find throttle_thermal_policy path
            policy_path = self._find_throttle_thermal_policy()
            if policy_path:
                result["available"] = True
                result["policy_path"] = policy_path
                try:
                    with open(policy_path, 'r') as f:
                        result["current_policy"] = int(f.read().strip())
                except:
                    pass
            
            # Try to get fan speed from hwmon
            hwmon_base = "/sys/class/hwmon"
            if os.path.exists(hwmon_base):
                for hwmon in os.listdir(hwmon_base):
                    hwmon_path = os.path.join(hwmon_base, hwmon)
                    fan_path = os.path.join(hwmon_path, "fan1_input")
                    
                    if os.path.exists(fan_path):
                        try:
                            with open(fan_path, 'r') as f:
                                result["speed"] = int(f.read().strip())
                            break
                        except:
                            pass
        except Exception as e:
            decky.logger.error(f"Failed to get fan info: {e}")
        
        return result

    async def set_fan_mode(self, mode: str) -> bool:
        try:
            self.settings["fan_mode"] = mode
            await self.save_settings()
            
            # ROG Ally thermal policy values: 0=balanced, 1=silent/quiet, 2=turbo/performance
            # Note: Values 1 and 2 are swapped compared to other ASUS laptops
            mode_map = {"quiet": "1", "balanced": "0", "performance": "2", "auto": "0"}
            policy_value = mode_map.get(mode, "0")
            
            # Find and write to throttle_thermal_policy
            policy_path = self._find_throttle_thermal_policy()
            if policy_path:
                try:
                    with open(policy_path, 'w') as f:
                        f.write(policy_value)
                    decky.logger.info(f"Set fan mode: {mode} (policy={policy_value}) via {policy_path}")
                    return True
                except PermissionError:
                    decky.logger.warning(f"Permission denied writing to {policy_path}")
                    # Try with subprocess as fallback
                    try:
                        result = subprocess.run(
                            ["tee", policy_path],
                            input=policy_value,
                            capture_output=True,
                            text=True
                        )
                        if result.returncode == 0:
                            decky.logger.info(f"Set fan mode via tee: {mode} (policy={policy_value})")
                            return True
                    except Exception as e:
                        decky.logger.error(f"tee fallback failed: {e}")
                    return False
                except Exception as e:
                    decky.logger.error(f"Failed to write to {policy_path}: {e}")
                    return False
            
            decky.logger.warning("Fan control not available - throttle_thermal_policy not found")
            decky.logger.info(f"Checked paths: {ASUS_WMI_PATH}/throttle_thermal_policy and hwmon subdirs")
            return False
        except Exception as e:
            decky.logger.error(f"Failed to set fan mode: {e}")
            return False

    async def get_fan_diagnostics(self) -> dict:
        """Get diagnostic info about fan control paths for debugging"""
        result = {
            "asus_wmi_exists": os.path.exists(ASUS_WMI_PATH),
            "throttle_policy_path": "",
            "throttle_policy_value": -1,
            "fan_boost_mode_path": "",
            "fan_boost_mode_value": -1,
            "fan_curve_enable_path": "",
            "available_files": []
        }
        
        try:
            # Check direct throttle_thermal_policy
            policy_path = os.path.join(ASUS_WMI_PATH, "throttle_thermal_policy")
            if os.path.exists(policy_path):
                result["throttle_policy_path"] = policy_path
                try:
                    with open(policy_path, 'r') as f:
                        result["throttle_policy_value"] = int(f.read().strip())
                except:
                    pass
            
            # Check fan_boost_mode (alternative on some models)
            boost_path = os.path.join(ASUS_WMI_PATH, "fan_boost_mode")
            if os.path.exists(boost_path):
                result["fan_boost_mode_path"] = boost_path
                try:
                    with open(boost_path, 'r') as f:
                        result["fan_boost_mode_value"] = int(f.read().strip())
                except:
                    pass
            
            # Check fan_curve_enable
            curve_path = os.path.join(ASUS_WMI_PATH, "fan_curve_enable")
            if os.path.exists(curve_path):
                result["fan_curve_enable_path"] = curve_path
            
            # List all files in asus-nb-wmi
            if os.path.exists(ASUS_WMI_PATH):
                result["available_files"] = os.listdir(ASUS_WMI_PATH)
            
            decky.logger.info(f"Fan diagnostics: {result}")
        except Exception as e:
            decky.logger.error(f"Fan diagnostics error: {e}")
        
        return result

    async def set_tdp_override(self, enabled: bool) -> bool:
        try:
            self.settings["tdp_override"] = enabled
            await self.save_settings()
            decky.logger.info(f"TDP override {'enabled' if enabled else 'disabled'}")
            return True
        except Exception as e:
            decky.logger.error(f"Failed to set TDP override: {e}")
            return False

    async def get_tdp_settings(self) -> dict:
        return {
            "tdp": self.settings.get("custom_tdp", 15),
            "min": 5,
            "max": 30,
            "tdp_override": self.settings.get("tdp_override", False),
            "use_external_tdp": self.settings.get("use_external_tdp", False),
            "available": os.path.exists(RYZENADJ_PATH) or os.path.exists("/sys/devices/platform/asus-nb-wmi")
        }

    async def set_use_external_tdp(self, enabled: bool) -> bool:
        """Enable/disable external TDP management (e.g., SimpleDeckyTDP)"""
        try:
            self.settings["use_external_tdp"] = enabled
            await self.save_settings()
            decky.logger.info(f"External TDP management {'enabled' if enabled else 'disabled'}")
            return True
        except Exception as e:
            decky.logger.error(f"Failed to set external TDP mode: {e}")
            return False

    async def set_tdp(self, tdp: int) -> bool:
        try:
            tdp = max(5, min(30, tdp))
            self.settings["custom_tdp"] = tdp
            await self.save_settings()
            
            tdp_set = False
            
            ppt_paths = [
                os.path.join(ASUS_WMI_PATH, "ppt_pl1_spl"),
                os.path.join(ASUS_WMI_PATH, "ppt_pl2_sppt"),
                os.path.join(ASUS_WMI_PATH, "ppt_apu_sppt"),
                os.path.join(ASUS_WMI_PATH, "ppt_fppt"),
            ]
            
            for ppt_path in ppt_paths:
                if os.path.exists(ppt_path):
                    try:
                        with open(ppt_path, 'w') as f:
                            f.write(str(tdp))
                        tdp_set = True
                    except PermissionError:
                        decky.logger.warning(f"Permission denied writing to {ppt_path}")
            
            if tdp_set:
                decky.logger.info(f"Set TDP to {tdp}W via ASUS WMI")
                return True
            
            if os.path.exists(RYZENADJ_PATH):
                tdp_mw = tdp * 1000
                subprocess.run(
                    [RYZENADJ_PATH, f"--stapm-limit={tdp_mw}", f"--fast-limit={tdp_mw}", f"--slow-limit={tdp_mw}"],
                    capture_output=True
                )
                decky.logger.info(f"Set TDP to {tdp}W via ryzenadj")
                return True
            
            decky.logger.warning("No TDP control method available")
            return False
        except Exception as e:
            decky.logger.error(f"Failed to set TDP: {e}")
            return False

    async def get_charge_limit(self) -> dict:
        return {
            "limit": self.settings.get("charge_limit", 100),
            "available": os.path.exists(os.path.join(ASUS_WMI_PATH, "charge_control_end_threshold"))
        }

    async def set_charge_limit(self, limit: int) -> bool:
        try:
            limit = max(60, min(100, limit))
            self.settings["charge_limit"] = limit
            await self.save_settings()
            
            # ASUS WMI charge limit
            charge_path = os.path.join(ASUS_WMI_PATH, "charge_control_end_threshold")
            if os.path.exists(charge_path):
                with open(charge_path, 'w') as f:
                    f.write(str(limit))
                decky.logger.info(f"Set charge limit to {limit}%")
                return True
            
            return True
        except Exception as e:
            decky.logger.error(f"Failed to set charge limit: {e}")
            return False


    async def set_brightness(self, brightness: int) -> bool:
        """Set screen brightness (0-100)"""
        try:
            brightness = max(0, min(100, brightness))
            
            if os.path.exists(BACKLIGHT_PATH):
                for device in os.listdir(BACKLIGHT_PATH):
                    device_path = os.path.join(BACKLIGHT_PATH, device)
                    brightness_path = os.path.join(device_path, "brightness")
                    max_path = os.path.join(device_path, "max_brightness")
                    
                    if os.path.exists(brightness_path) and os.path.exists(max_path):
                        with open(max_path, 'r') as f:
                            maximum = int(f.read().strip())
                        
                        hw_brightness = int((brightness / 100) * maximum)
                        
                        with open(brightness_path, 'w') as f:
                            f.write(str(hw_brightness))
                        
                        decky.logger.info(f"Set brightness to {brightness}%")
                        return True
            
            return False
            
        except Exception as e:
            decky.logger.error(f"Failed to set brightness: {e}")
            return False

    async def get_cpu_settings(self) -> dict:
        """Get current SMT and CPU boost settings"""
        smt_path = "/sys/devices/system/cpu/smt/control"
        boost_path = "/sys/devices/system/cpu/cpufreq/boost"
        
        result = {
            "smt_enabled": True,
            "smt_available": os.path.exists(smt_path),
            "boost_enabled": True,
            "boost_available": os.path.exists(boost_path)
        }
        
        try:
            if os.path.exists(smt_path):
                with open(smt_path, 'r') as f:
                    smt_state = f.read().strip()
                result["smt_enabled"] = smt_state == "on"
            
            if os.path.exists(boost_path):
                with open(boost_path, 'r') as f:
                    boost_state = f.read().strip()
                result["boost_enabled"] = boost_state == "1"
        except Exception as e:
            decky.logger.error(f"Failed to read CPU settings: {e}")
        
        return result

    async def set_smt_enabled(self, enabled: bool) -> bool:
        """Enable or disable Simultaneous Multi-Threading (SMT)"""
        try:
            smt_path = "/sys/devices/system/cpu/smt/control"
            
            if not os.path.exists(smt_path):
                decky.logger.warning("SMT control not available")
                return False
            
            value = "on" if enabled else "off"
            with open(smt_path, 'w') as f:
                f.write(value)
            
            self.settings["smt_enabled"] = enabled
            await self.save_settings()
            
            decky.logger.info(f"SMT {'enabled' if enabled else 'disabled'}")
            return True
            
        except PermissionError:
            decky.logger.error("Permission denied setting SMT - requires root")
            return False
        except Exception as e:
            decky.logger.error(f"Failed to set SMT: {e}")
            return False

    async def set_cpu_boost_enabled(self, enabled: bool) -> bool:
        """Enable or disable CPU boost"""
        try:
            boost_path = "/sys/devices/system/cpu/cpufreq/boost"
            
            if not os.path.exists(boost_path):
                decky.logger.warning("CPU boost control not available")
                return False
            
            value = "1" if enabled else "0"
            with open(boost_path, 'w') as f:
                f.write(value)
            
            self.settings["cpu_boost_enabled"] = enabled
            await self.save_settings()
            
            decky.logger.info(f"CPU boost {'enabled' if enabled else 'disabled'}")
            return True
            
        except PermissionError:
            decky.logger.error("Permission denied setting CPU boost - requires root")
            return False
        except Exception as e:
            decky.logger.error(f"Failed to set CPU boost: {e}")
            return False
