from typing import Literal


class RgbMode:
    SOLID = "solid"
    PULSE = "pulse"
    RAINBOW = "rainbow"
    SPIRAL = "spiral"
    DUALITY = "duality"


def buf(values: list) -> bytes:
    return bytes(values)
