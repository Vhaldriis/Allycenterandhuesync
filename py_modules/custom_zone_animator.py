#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Custom Zone Keyframe Animator
Software-based keyframe animation engine for devices that support per-zone color control
but lack hardware keyframe mechanism.
"""

import threading
import time
from typing import Callable, List, Optional

from config import logger, SOFTWARE_EFFECT_UPDATE_RATE


class KeyframeAnimator:
    def __init__(
        self,
        keyframes: List[List[List[int]]],
        set_zones_callback: Callable[[List[List[int]], List[List[int]]], None],
        speed: int = 10,
        brightness: int = 100,
        update_rate: float = SOFTWARE_EFFECT_UPDATE_RATE,
        num_left_zones: int = 4,
        num_right_zones: int = 4,
    ):
        if not keyframes or len(keyframes) < 1:
            raise ValueError("At least one keyframe is required")

        total_zones = num_left_zones + num_right_zones
        for i, frame in enumerate(keyframes):
            if len(frame) != total_zones:
                raise ValueError(
                    f"Keyframe {i} has {len(frame)} zones, expected {total_zones}"
                )
            for j, color in enumerate(frame):
                if len(color) != 3:
                    raise ValueError(
                        f"Keyframe {i}, zone {j}: Invalid RGB color {color}"
                    )

        self.keyframes = keyframes
        self.set_zones_callback = set_zones_callback
        self.speed = max(0, min(20, speed))
        self.brightness = max(0, min(100, brightness))
        self.update_rate = update_rate
        self.num_left_zones = num_left_zones
        self.num_right_zones = num_right_zones

        min_frame_duration = 0.2
        max_frame_duration = 5.0
        self.frame_duration = max_frame_duration - (
            (max_frame_duration - min_frame_duration) * self.speed / 20
        )

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        logger.info(
            f"KeyframeAnimator initialized: {len(keyframes)} frames, "
            f"speed={speed}, brightness={brightness}, "
            f"frame_duration={self.frame_duration:.2f}s"
        )

    def _interpolate_color(self, color1: List[int], color2: List[int], t: float) -> List[int]:
        return [
            int(color1[0] + (color2[0] - color1[0]) * t),
            int(color1[1] + (color2[1] - color1[1]) * t),
            int(color1[2] + (color2[2] - color1[2]) * t),
        ]

    def _interpolate_frame(self, frame1: List[List[int]], frame2: List[List[int]], t: float) -> List[List[int]]:
        return [
            self._interpolate_color(frame1[i], frame2[i], t)
            for i in range(len(frame1))
        ]

    def _apply_brightness(self, frame: List[List[int]]) -> List[List[int]]:
        if self.brightness >= 100:
            return frame

        brightness_factor = self.brightness / 100.0
        return [
            [
                int(color[0] * brightness_factor),
                int(color[1] * brightness_factor),
                int(color[2] * brightness_factor),
            ]
            for color in frame
        ]

    def _get_current_frame(self, progress: float) -> List[List[int]]:
        num_frames = len(self.keyframes)
        total_progress = progress * num_frames
        frame_index = int(total_progress) % num_frames
        next_frame_index = (frame_index + 1) % num_frames
        frame_progress = total_progress - int(total_progress)

        frame1 = self.keyframes[frame_index]
        frame2 = self.keyframes[next_frame_index]
        interpolated = self._interpolate_frame(frame1, frame2, frame_progress)
        return self._apply_brightness(interpolated)

    def _split_frame(self, frame: List[List[int]]) -> tuple[List[List[int]], List[List[int]]]:
        left_colors = frame[: self.num_left_zones]
        right_colors = frame[self.num_left_zones : self.num_left_zones + self.num_right_zones]
        return left_colors, right_colors

    def _animation_loop(self):
        start_time = time.time()
        cycle_duration = self.frame_duration * len(self.keyframes)
        sleep_interval = 1.0 / self.update_rate

        logger.info(
            f"Animation loop started: cycle_duration={cycle_duration:.2f}s, "
            f"update_rate={self.update_rate}Hz"
        )

        while self._running:
            try:
                elapsed = time.time() - start_time
                progress = (elapsed % cycle_duration) / cycle_duration

                current_frame = self._get_current_frame(progress)

                left_colors, right_colors = self._split_frame(current_frame)
                self.set_zones_callback(left_colors, right_colors)

                time.sleep(sleep_interval)

            except Exception as e:
                logger.error(f"Error in animation loop: {e}", exc_info=True)
                time.sleep(0.1)

    def start(self):
        with self._lock:
            if self._running:
                logger.warning("Animation already running")
                return

            if len(self.keyframes) == 1:
                logger.info("Single frame detected, setting static colors without animation loop")
                frame = self._apply_brightness(self.keyframes[0])
                left_colors, right_colors = self._split_frame(frame)
                self.set_zones_callback(left_colors, right_colors)
                logger.debug(f"Set single frame static colors: brightness={self.brightness}")
                return

            self._running = True
            self._thread = threading.Thread(target=self._animation_loop, daemon=True)
            self._thread.start()
            logger.info("Animation started")

    def stop(self):
        with self._lock:
            if not self._running:
                return

            self._running = False
            if self._thread:
                self._thread.join(timeout=2.0)
                self._thread = None
            logger.info("Animation stopped")

    def is_running(self) -> bool:
        return self._running
