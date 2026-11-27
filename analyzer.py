import random
from typing import Any, Dict, List, Optional, Tuple


def _linear_slope(values: List[float]) -> float:
    """Compute simple ordinary least squares slope across sequential points."""
    n = len(values)
    if n < 3:
        return 0.0
    x_mean = (n - 1) / 2.0
    y_mean = sum(values) / n
    num = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(values))
    den = sum((i - x_mean) ** 2 for i in range(n))
    return num / den if den > 0 else 0.0


def evaluate_reading(
    eq: Dict[str, Any],
    temp: float,
    vib: float,
    press: float,
    recent_telemetry: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[str, float, str, List[Dict[str, Any]]]:
    """
    Evaluate equipment sensor readings against thresholds and recent trend.

    Returns:
        (status, health_score, ai_risk_level, anomalies)
    """
    anomalies: List[Dict[str, Any]] = []

    # 1. Threshold checks
    if temp >= eq["temp_crit"]:
        anomalies.append(
            {
                "anomaly_type": "溫度過高",
                "severity": "嚴重",
                "metric_name": "溫度",
                "measured_value": round(temp, 2),
                "threshold_value": eq["temp_crit"],
                "unit": eq["temp_unit"],
                "message": (
                    f"溫度超過嚴重上限 ({temp:.2f}{eq['temp_unit']} >= "
                    f"{eq['temp_crit']}{eq['temp_unit']})"
                ),
            }
        )
    elif temp >= eq["temp_warn"]:
        anomalies.append(
            {
                "anomaly_type": "溫度過高",
                "severity": "預警",
                "metric_name": "溫度",
                "measured_value": round(temp, 2),
                "threshold_value": eq["temp_warn"],
                "unit": eq["temp_unit"],
                "message": (
                    f"溫度超過預警門檻 ({temp:.2f}{eq['temp_unit']} >= "
                    f"{eq['temp_warn']}{eq['temp_unit']})"
                ),
            }
        )

    if vib >= eq["vib_crit"]:
        anomalies.append(
            {
                "anomaly_type": "震動異常",
                "severity": "嚴重",
                "metric_name": "震動",
                "measured_value": round(vib, 2),
                "threshold_value": eq["vib_crit"],
                "unit": eq["vib_unit"],
                "message": (
                    f"震動幅值超過嚴重上限 ({vib:.2f}{eq['vib_unit']} >= "
                    f"{eq['vib_crit']}{eq['vib_unit']})"
                ),
            }
        )
    elif vib >= eq["vib_warn"]:
        anomalies.append(
            {
                "anomaly_type": "震動異常",
                "severity": "預警",
                "metric_name": "震動",
                "measured_value": round(vib, 2),
                "threshold_value": eq["vib_warn"],
                "unit": eq["vib_unit"],
                "message": (
                    f"震動幅值超過預警門檻 ({vib:.2f}{eq['vib_unit']} >= "
                    f"{eq['vib_warn']}{eq['vib_unit']})"
                ),
            }
        )

    press_delta = abs(press - eq["press_nominal"])
    if press_delta >= eq["press_crit_delta"]:
        bound = round(
            eq["press_nominal"]
            + (eq["press_crit_delta"] if press >= eq["press_nominal"] else -eq["press_crit_delta"]),
            2,
        )
        anomalies.append(
            {
                "anomaly_type": "壓力不穩定",
                "severity": "嚴重",
                "metric_name": "壓力",
                "measured_value": round(press, 2),
                "threshold_value": bound,
                "unit": eq["press_unit"],
                "message": (
                    f"腔壓嚴重偏移 ({press:.2f}{eq['press_unit']}，"
                    f"基準 {eq['press_nominal']}±{eq['press_crit_delta']}{eq['press_unit']})"
                ),
            }
        )
    elif press_delta >= eq["press_warn_delta"]:
        bound = round(
            eq["press_nominal"]
            + (eq["press_warn_delta"] if press >= eq["press_nominal"] else -eq["press_warn_delta"]),
            2,
        )
        anomalies.append(
            {
                "anomaly_type": "壓力不穩定",
                "severity": "預警",
                "metric_name": "壓力",
                "measured_value": round(press, 2),
                "threshold_value": bound,
                "unit": eq["press_unit"],
                "message": (
                    f"腔壓波動超過預警範圍 ({press:.2f}{eq['press_unit']}，"
                    f"基準 {eq['press_nominal']}±{eq['press_warn_delta']}{eq['press_unit']})"
                ),
            }
        )

    # 2. Health score calculation (0-100)
    temp_span = max(0.1, eq["temp_crit"] - eq["temp_nominal"])
    vib_span = max(0.1, eq["vib_crit"] - eq["vib_nominal"])
    press_span = max(0.1, eq["press_crit_delta"])

    temp_ratio = max(0.0, (temp - eq["temp_nominal"]) / temp_span)
    vib_ratio = max(0.0, (vib - eq["vib_nominal"]) / vib_span)
    press_ratio = max(0.0, press_delta / press_span)

    worst_ratio = max(temp_ratio, vib_ratio, press_ratio)
    avg_ratio = (temp_ratio + vib_ratio + press_ratio) / 3.0
    penalty = (worst_ratio * 42.0) + (avg_ratio * 18.0)

    # 3. AI/Statistical Trend Early Warning (slope over recent window)
    trend_risk = False
    if recent_telemetry and len(recent_telemetry) >= 5:
        tail = recent_telemetry[-6:]
        temps = [float(r["temperature"]) for r in tail] + [temp]
        vibs = [float(r["vibration"]) for r in tail] + [vib]
        temp_slope = _linear_slope(temps)
        vib_slope = _linear_slope(vibs)

        temp_warn_margin = max(0.1, eq["temp_warn"] - eq["temp_nominal"])
        vib_warn_margin = max(0.1, eq["vib_warn"] - eq["vib_nominal"])

        if (
            temp_slope > temp_warn_margin * 0.08
            and temp > eq["temp_nominal"] + temp_warn_margin * 0.55
            and temp < eq["temp_warn"]
        ):
            trend_risk = True
            penalty += 10.0
            anomalies.append(
                {
                    "anomaly_type": "AI 趨勢預警",
                    "severity": "預警",
                    "metric_name": "溫度",
                    "measured_value": round(temp, 2),
                    "threshold_value": eq["temp_warn"],
                    "unit": eq["temp_unit"],
                    "message": (
                        f"趨勢分析偵測到溫度持續攀升 (斜率 +{temp_slope:.2f}{eq['temp_unit']}/週期)，"
                        f"預測即將逼近預警門檻 {eq['temp_warn']}{eq['temp_unit']}"
                    ),
                }
            )
        elif (
            vib_slope > vib_warn_margin * 0.08
            and vib > eq["vib_nominal"] + vib_warn_margin * 0.55
            and vib < eq["vib_warn"]
        ):
            trend_risk = True
            penalty += 10.0
            anomalies.append(
                {
                    "anomaly_type": "AI 趨勢預警",
                    "severity": "預警",
                    "metric_name": "震動",
                    "measured_value": round(vib, 2),
                    "threshold_value": eq["vib_warn"],
                    "unit": eq["vib_unit"],
                    "message": (
                        f"趨勢分析偵測到震動幅值持續升高 (斜率 +{vib_slope:.2f}{eq['vib_unit']}/週期)，"
                        f"建議提前檢查軸承或氣浮模組"
                    ),
                }
            )

    health_score = round(max(5.0, min(100.0, 100.0 - penalty)), 1)

    has_critical = any(a["severity"] == "嚴重" for a in anomalies)
    has_warning = any(a["severity"] == "預警" for a in anomalies)

    if eq["status"] == "維修中":
        status = "維修中"
    elif has_critical:
        status = "嚴重故障"
    elif has_warning:
        status = "預警中"
    else:
        status = "正常運作"

    if has_critical or health_score < 60.0:
        ai_risk_level = "高風險"
    elif has_warning or trend_risk or health_score < 82.0:
        ai_risk_level = "中風險"
    else:
        ai_risk_level = "低風險"

    return status, health_score, ai_risk_level, anomalies


def generate_next_reading(
    eq: Dict[str, Any],
    inject_fault: Optional[str] = None,
    severity: str = "預警",
) -> Tuple[float, float, float]:
    """
    Generate the next simulated sensor reading (temperature, vibration, pressure).
    If inject_fault is provided ('temp', 'vib', 'press'), produce an anomaly spike.
    """
    curr_t = float(eq["current_temp"])
    curr_v = float(eq["current_vib"])
    curr_p = float(eq["current_press"])

    if inject_fault == "temp":
        if severity == "嚴重":
            target_t = eq["temp_crit"] + random.uniform(1.5, 4.5)
        else:
            target_t = (eq["temp_warn"] + eq["temp_crit"]) / 2.0 + random.uniform(0.2, 1.2)
        return round(target_t, 2), round(curr_v + random.uniform(-0.03, 0.05), 2), round(curr_p, 2)

    if inject_fault == "vib":
        if severity == "嚴重":
            target_v = eq["vib_crit"] + random.uniform(0.25, 0.7)
        else:
            target_v = (eq["vib_warn"] + eq["vib_crit"]) / 2.0 + random.uniform(0.05, 0.2)
        return round(curr_t, 2), round(target_v, 2), round(curr_p, 2)

    if inject_fault == "press":
        sign = random.choice([-1, 1])
        if severity == "嚴重":
            delta = eq["press_crit_delta"] * random.uniform(1.12, 1.35)
        else:
            delta = (eq["press_warn_delta"] + eq["press_crit_delta"]) / 2.0
        target_p = max(0.1, eq["press_nominal"] + sign * delta)
        return round(curr_t, 2), round(curr_v, 2), round(target_p, 2)

    # Mean-reverting smooth random walk with occasional natural drift
    temp_span = max(0.5, eq["temp_warn"] - eq["temp_nominal"])
    vib_span = max(0.15, eq["vib_warn"] - eq["vib_nominal"])
    press_span = max(0.2, eq["press_warn_delta"])

    # If currently in warning/fault without maintenance, keep elevated with slight fluctuation
    if eq["status"] in ("預警中", "嚴重故障"):
        next_t = curr_t + random.uniform(-temp_span * 0.04, temp_span * 0.06)
        next_v = max(0.05, curr_v + random.uniform(-vib_span * 0.05, vib_span * 0.06))
        next_p = max(0.1, curr_p + random.uniform(-press_span * 0.08, press_span * 0.08))
    else:
        next_t = curr_t + 0.35 * (eq["temp_nominal"] - curr_t) + random.gauss(0, temp_span * 0.05)
        next_v = max(
            0.05,
            curr_v + 0.35 * (eq["vib_nominal"] - curr_v) + random.gauss(0, vib_span * 0.06),
        )
        next_p = max(
            0.1,
            curr_p + 0.4 * (eq["press_nominal"] - curr_p) + random.gauss(0, press_span * 0.08),
        )

        # Small 4% chance of natural micro-drift on a healthy tool
        if random.random() < 0.04:
            next_t += temp_span * random.uniform(0.35, 0.6)

    return round(next_t, 2), round(next_v, 2), round(next_p, 2)
