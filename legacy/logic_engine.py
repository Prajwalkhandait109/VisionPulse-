"""
AI Gateway — Logic Engine
Line Crossing | Occupancy Alert | In/Out Counting | Head Count
Consumes tracking metadata, produces events.
"""
import numpy as np
from typing import List, Dict, Tuple, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict
import time
import logging

logger = logging.getLogger(__name__)

class EventType(Enum):
    LINE_CROSS = "LINE"
    OCCUPANCY = "ZONE"
    COUNT = "COUNT"
    HEAD_COUNT = "HEAD"

class Direction(Enum):
    IN = "in"
    OUT = "out"
    UNKNOWN = "unknown"

@dataclass
class LineConfig:
    """Normalized 0-1 crossing line."""
    name: str
    x1: float; y1: float; x2: float; y2: float
    swap_direction: bool = False

@dataclass
class ZoneConfig:
    """Normalized 0-1 polygon."""
    name: str
    points: List[Tuple[float, float]]  # [(x,y), ...]
    max_occupancy: int = 20
    alert_cooldown: float = 30.0  # seconds

@dataclass
class LogicState:
    """Per-camera persistent state."""
    in_count: int = 0
    out_count: int = 0
    current_head_count: int = 0
    last_positions: Dict[int, np.ndarray] = field(default_factory=dict)
    crossed_flags: Dict[int, Dict[str, bool]] = field(default_factory=lambda: defaultdict(dict))
    zone_counts: Dict[str, int] = field(default_factory=dict)
    last_alert_time: Dict[str, float] = field(default_factory=dict)


class LineCrossingDetector:
    """Detects objects crossing a defined line, determines IN/OUT direction."""

    @staticmethod
    def _cross_product(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> float:
        """Cross product: vector AB × vector AP."""
        return (bx - ax) * (py - ay) - (by - ay) * (px - ax)

    @staticmethod
    def check_crossing(prev_pos: np.ndarray, curr_pos: np.ndarray,
                       line: LineConfig, img_w: int, img_h: int) -> Optional[Direction]:
        """
        Check if object moved from one side of line to the other.
        Returns Direction.IN or Direction.OUT, or None if no crossing.
        """
        x1, y1 = line.x1 * img_w, line.y1 * img_h
        x2, y2 = line.x2 * img_w, line.y2 * img_h

        d1 = LineCrossingDetector._cross_product(x1, y1, x2, y2, prev_pos[0], prev_pos[1])
        d2 = LineCrossingDetector._cross_product(x1, y1, x2, y2, curr_pos[0], curr_pos[1])

        if d1 * d2 >= 0:  # Same side (or on line)
            return None

        # Crossing occurred — determine direction
        # Direction: which side is "IN"
        # Default: if crossing from d1>0 side to d2>0 side, that's IN
        # With swap_direction, flip it
        is_in = (d1 > 0 and d2 < 0)
        if line.swap_direction:
            is_in = not is_in

        return Direction.IN if is_in else Direction.OUT


class OccupancyDetector:
    """Monitors polygon zones for occupancy count."""

    @staticmethod
    def point_in_polygon(px: float, py: float, points: List[Tuple[float, float]],
                         img_w: int, img_h: int) -> bool:
        """Ray-casting algorithm for point-in-polygon test."""
        poly = [(p[0] * img_w, p[1] * img_h) for p in points]
        n = len(poly)
        inside = False
        j = n - 1
        for i in range(n):
            xi, yi = poly[i]
            xj, yj = poly[j]
            if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi) + xi):
                inside = not inside
            j = i
        return inside

    @staticmethod
    def count_in_zone(tracks: List[Any], zone: ZoneConfig, img_w: int, img_h: int) -> int:
        """Count tracks whose center point is inside the zone polygon."""
        count = 0
        for t in tracks:
            if t.center is not None:
                if OccupancyDetector.point_in_polygon(t.center[0], t.center[1], zone.points, img_w, img_h):
                    count += 1
        return count


class LogicEngine:
    """
    Main logic engine. Processes tracking results per camera and
    produces events: line crossing, occupancy alerts, counts, head count.
    """

    def __init__(self):
        self._states: Dict[str, LogicState] = defaultdict(LogicState)
        self._line_detector = LineCrossingDetector()
        self._zone_detector = OccupancyDetector()

    def get_state(self, camera_code: str) -> LogicState:
        return self._states[camera_code]

    def reset_counts(self, camera_code: str):
        state = self._states[camera_code]
        state.in_count = 0
        state.out_count = 0
        state.current_head_count = 0
        state.last_positions.clear()
        state.crossed_flags.clear()
        state.zone_counts.clear()
        logger.info(f"[{camera_code}] Counters reset")

    def process(self, camera_code: str, tracks: List[Any],
                lines: List[LineConfig], zones: List[ZoneConfig],
                img_w: int, img_h: int) -> List[Dict]:
        """
        Process a frame's tracking results and produce events.
        Returns list of event dicts.
        """
        state = self._states[camera_code]
        events = []
        now = time.time()

        # ── Line Crossing ────────────────────────────
        for line in lines:
            line_id = line.name
            for t in tracks:
                tid = t.track_id
                if t.center is None:
                    continue

                prev_pos = state.last_positions.get(tid)
                if prev_pos is not None:
                    direction = self._line_detector.check_crossing(prev_pos, t.center, line, img_w, img_h)
                    if direction is not None:
                        # Avoid double-counting: only trigger once per line per track
                        already_crossed = state.crossed_flags.get(tid, {}).get(line_id, False)
                        if not already_crossed:
                            state.crossed_flags[tid][line_id] = True
                            if direction == Direction.IN:
                                state.in_count += 1
                            else:
                                state.out_count += 1

                            events.append({
                                "event_type": EventType.LINE_CROSS.value,
                                "camera_code": camera_code,
                                "track_id": tid,
                                "line_name": line_id,
                                "direction": direction.value,
                                "timestamp": now,
                                "in_total": state.in_count,
                                "out_total": state.out_count,
                            })

        # ── Occupancy / Zone ─────────────────────────
        for zone in zones:
            count = self._zone_detector.count_in_zone(tracks, zone, img_w, img_h)
            prev_count = state.zone_counts.get(zone.name, 0)
            state.zone_counts[zone.name] = count

            # Alert on threshold exceed with cooldown
            if count > zone.max_occupancy:
                last_alert = state.last_alert_time.get(zone.name, 0)
                if now - last_alert > zone.alert_cooldown:
                    state.last_alert_time[zone.name] = now
                    events.append({
                        "event_type": EventType.OCCUPANCY.value,
                        "camera_code": camera_code,
                        "zone_name": zone.name,
                        "occupancy": count,
                        "max_allowed": zone.max_occupancy,
                        "timestamp": now,
                    })

        # ── Head Count (snapshot) ─────────────────────
        state.current_head_count = len(tracks)

        # ── Periodic COUNT event (every processed frame, or throttle) ──
        # Throttled to every ~5 seconds for events table
        events.append({
            "event_type": EventType.COUNT.value,
            "camera_code": camera_code,
            "in_count": state.in_count,
            "out_count": state.out_count,
            "head_count": state.current_head_count,
            "timestamp": now,
        })

        # ── Save positions for next frame ──────────────
        for t in tracks:
            if t.center is not None:
                state.last_positions[t.track_id] = t.center.copy()

        return events

    def get_summary(self, camera_code: str) -> Dict:
        """Get current counts for a camera."""
        s = self._states[camera_code]
        return {
            "in_count": s.in_count,
            "out_count": s.out_count,
            "head_count": s.current_head_count,
            "inside": s.in_count - s.out_count,
            "zone_counts": dict(s.zone_counts),
        }
