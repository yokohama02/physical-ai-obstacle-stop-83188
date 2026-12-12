"""Fail-shut, ROS-independent approach-risk inference prototype.

No ROS imports, publishers, velocity commands, or Gazebo controls.
A decision of GO_AI is data only; it cannot move a robot.
"""
from collections import deque
from dataclasses import dataclass
import math
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Limits:
    min_distance: float = 0.12
    max_distance: float = 3.50
    watchdog_stop_m: float = 1.05
    startup_clear_m: float = 1.60
    scan_timeout_s: float = 0.70
    expected_step_min_s: float = 0.05
    expected_step_max_s: float = 0.45
    history_size: int = 6
    max_estimated_closing_mps: float = 1.5
    stop_probability: float = 0.50


LIMITS = Limits()


def scan_front(angle_min, angle_increment, range_min, range_max, ranges):
    """Match the submission's OP395 front-sector scan selection contract."""
    try:
        a, inc, lo, hi = map(float, (angle_min, angle_increment, range_min, range_max))
        if not all(math.isfinite(x) for x in (a, inc, lo, hi)) or inc == 0 or lo < 0 or hi <= lo:
            return "STOP_SCAN_METADATA", None
        if ranges is None or len(ranges) == 0:
            return "STOP_SCAN_EMPTY", None
        valid = []
        for index, raw in enumerate(ranges):
            theta = math.atan2(math.sin(a + index * inc), math.cos(a + index * inc))
            if abs(theta) > math.radians(15):
                continue
            try:
                dist = float(raw)
            except (ValueError, TypeError, OverflowError):
                continue
            if math.isfinite(dist) and lo <= dist <= hi:
                valid.append(dist)
        if not valid:
            return "STOP_SCAN_NO_VALID_DISTANCE", None
        nearest = min(valid)
        return ("STOP_OBSTACLE" if nearest <= LIMITS.watchdog_stop_m else "ALLOW"), nearest
    except (ValueError, TypeError, OverflowError, AttributeError):
        return "STOP_SCAN_INVALID", None


class ApproachModel:
    """Validated 2-feature logistic model (front distance, positive closing rate)."""

    def __init__(self, model_path):
        self.path = Path(model_path)
        try:
            with np.load(self.path, allow_pickle=False) as data:
                if set(data.files) != {"weights", "mean", "scale", "feature_names", "model_version"}:
                    raise ValueError("BAD_MODEL_KEYS")
                self.weights = np.asarray(data["weights"], dtype=np.float64).copy()
                self.mean = np.asarray(data["mean"], dtype=np.float64).copy()
                self.scale = np.asarray(data["scale"], dtype=np.float64).copy()
                names = list(np.asarray(data["feature_names"]).tolist())
                ver = int(np.asarray(data["model_version"]).item())
            if self.weights.shape != (3,) or self.mean.shape != (2,) or self.scale.shape != (2,):
                raise ValueError("BAD_MODEL_SHAPE")
            if names != ["front_m", "closing_mps"] or ver != 1:
                raise ValueError("BAD_MODEL_SCHEMA")
            if not (np.all(np.isfinite(self.weights)) and np.all(np.isfinite(self.mean))
                    and np.all(np.isfinite(self.scale)) and np.all(self.scale > 1e-9)):
                raise ValueError("BAD_MODEL_VALUES")
        except Exception as exc:
            raise ValueError("STOP_MODEL_LOAD_ERROR") from exc

    def probability_stop(self, front_m, closing_mps):
        try:
            v = np.asarray([float(front_m), float(closing_mps)], dtype=np.float64)
            if not np.all(np.isfinite(v)):
                raise ValueError("INVALID_FEATURES")
            z = float(self.weights[0] + np.dot(self.weights[1:], (v - self.mean) / self.scale))
            if not math.isfinite(z):
                raise ValueError("INVALID_LOGIT")
            z = min(40.0, max(-40.0, z))
            return 1.0 / (1.0 + math.exp(-z))
        except (ValueError, TypeError, OverflowError, FloatingPointError) as exc:
            raise ValueError("STOP_AI_INFERENCE_ERROR") from exc


class ApproachController:
    """Offline state machine. Latched STOP cannot be reset on this instance."""

    def __init__(self, model=None, model_path=None, limits=LIMITS):
        self.limits = limits
        self.samples = deque(maxlen=limits.history_size)
        self.started = False
        self.latched = False
        self.stop_reason = None
        self.model_error = False
        self.model = model
        if model is None:
            try:
                self.model = ApproachModel(model_path)
            except Exception:
                self.model_error = True
                self._latch("STOP_MODEL_LOAD_ERROR")

    def _latch(self, reason):
        if not self.latched:
            self.stop_reason = reason
        self.latched = True

    def observe(self, distance, timestamp, scan_status="ALLOW"):
        if self.latched:
            return self.stop_reason
        if scan_status != "ALLOW":
            self._latch("STOP_OBSTACLE" if scan_status == "STOP_OBSTACLE" else "STOP_SCAN_INVALID")
            return self.stop_reason
        try:
            d, t = float(distance), float(timestamp)
        except (TypeError, ValueError, OverflowError):
            self._latch("STOP_DISTANCE_INVALID")
            return self.stop_reason
        if not math.isfinite(d) or not self.limits.min_distance <= d <= self.limits.max_distance:
            self._latch("STOP_DISTANCE_INVALID")
            return self.stop_reason
        if not math.isfinite(t) or t < 0:
            self._latch("STOP_TIME_INVALID")
            return self.stop_reason
        if self.samples:
            gap = t - self.samples[-1][0]
            if not math.isfinite(gap) or gap <= 0:
                self._latch("STOP_TIME_ORDER")
                return self.stop_reason
            if gap < self.limits.expected_step_min_s or gap > self.limits.expected_step_max_s:
                self._latch("STOP_SCAN_PERIOD")
                return self.stop_reason
        self.samples.append((t, d))
        if d <= self.limits.watchdog_stop_m:
            self._latch("STOP_SAFETY_DISTANCE")
            return self.stop_reason
        return "OBSERVED"

    def observe_laserscan(self, angle_min, angle_increment, range_min, range_max, ranges, timestamp):
        status, distance = scan_front(angle_min, angle_increment, range_min, range_max, ranges)
        return self.observe(distance, timestamp, scan_status=status)

    def estimate_features(self):
        if len(self.samples) < self.limits.history_size:
            raise ValueError("INSUFFICIENT_HISTORY")
        times = np.asarray([x[0] for x in self.samples], dtype=np.float64)
        ranges = np.asarray([x[1] for x in self.samples], dtype=np.float64)
        centered = times - times.mean()
        denominator = float(np.dot(centered, centered))
        if not math.isfinite(denominator) or denominator <= 1e-9:
            raise ValueError("DEGENERATE_HISTORY")
        slope = float(np.dot(centered, ranges - ranges.mean()) / denominator)
        closing = -slope
        if not math.isfinite(closing) or abs(closing) > self.limits.max_estimated_closing_mps:
            raise ValueError("INVALID_RATE")
        return float(ranges[-1]), max(0.0, closing)

    def evaluate(self, now, external_guard_status="ALLOW"):
        result = {"decision": "STOP_UNAVAILABLE", "front_m": None, "closing_mps": None,
                  "p_stop": None, "started": self.started, "latched": self.latched}
        try:
            current = float(now)
            if not math.isfinite(current) or current < 0:
                self._latch("STOP_TIME_INVALID")
            if external_guard_status != "ALLOW":
                self._latch("STOP_EXTERNAL_GUARD")
            if not self.latched and self.samples:
                age = current - self.samples[-1][0]
                if age < 0:
                    self._latch("STOP_TIME_ORDER")
                elif age > self.limits.scan_timeout_s:
                    self._latch("STOP_SCAN_TIMEOUT")
            if self.latched:
                result["decision"] = self.stop_reason
            elif not self.samples:
                result["decision"] = "WAIT_NO_SCAN"
            elif len(self.samples) < self.limits.history_size:
                result["decision"] = "WAIT_HISTORY"
            else:
                front, closing = self.estimate_features()
                result["front_m"] = front
                result["closing_mps"] = closing
                p = self.model.probability_stop(front, closing)
                result["p_stop"] = p
                if p >= self.limits.stop_probability:
                    self._latch("STOP_AI_RISK")
                    result["decision"] = self.stop_reason
                elif not self.started and front < self.limits.startup_clear_m:
                    result["decision"] = "WAIT_START_CLEAR"
                else:
                    self.started = True
                    result["decision"] = "GO_AI"
        except Exception:
            self._latch("STOP_AI_INFERENCE_ERROR")
            result["decision"] = self.stop_reason
        result["started"] = self.started
        result["latched"] = self.latched
        result["motion_allowed_data_only"] = result["decision"] == "GO_AI"
        return result


def fixed_stop(front_m):
    return float(front_m) <= LIMITS.watchdog_stop_m


def matched_predictive_rule(front_m, closing_mps, horizon_s=1.5, risk_floor_m=1.30):
    """Transparent rule baseline used to define synthetic training labels."""
    return (float(front_m) - max(0.0, float(closing_mps)) * horizon_s) <= risk_floor_m
