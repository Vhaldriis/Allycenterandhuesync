"""Minimal lib_hid stub for environments without pyhidapi installed.

Provides the subset of the HID API used by asus_led_device_hid:
- enumerate() -> list of device info dicts (empty by default)
- Device(path) -> object with write/close (no-op by default)
- HIDException exception

Real HID support requires installing pyhidapi (pip install pyhidapi) and
replacing this stub with the actual package. The sysfs LED path is used
first on ROG Ally, so basic RGB control works without this stub.
"""


class HIDException(Exception):
    pass


def enumerate():
    """Return list of HID device info dicts. Empty by default (no real HID)."""
    return []


class Device:
    """No-op HID device stub."""

    def __init__(self, path):
        self.path = path

    def write(self, data):
        # No-op: real HID writes would go here
        return None

    def close(self):
        return None
