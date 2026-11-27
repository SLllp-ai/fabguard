import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from flask import Flask, jsonify, render_template, request

from analyzer import evaluate_reading, generate_next_reading
from database import DEFAULT_DB_PATH, get_connection, init_db


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _row_to_dict(row: Any) -> Dict[str, Any]:
    return dict(row) if row is not None else {}


def _record_anomalies(
    conn: Any,
    equipment_id: str,
    timestamp: str,
    anomalies: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Persist detected anomalies unless an unresolved fault of the same type/severity is already open."""
    created: List[Dict[str, Any]] = []
    for item in anomalies:
        existing = conn.execute(
            """
            SELECT id, severity FROM fault_records
            WHERE equipment_id = ? AND anomaly_type = ? AND status != '已解決'
            ORDER BY id DESC LIMIT 1
            """,
            (equipment_id, item["anomaly_type"]),
        ).fetchone()

        if existing:
            # Escalate an open warning if severity increased to 嚴重
            if existing["severity"] == "預警" and item["severity"] == "嚴重":
                conn.execute(
                    """
                    UPDATE fault_records
                    SET severity = ?, measured_value = ?, threshold_value = ?,
                        message = ?, occurred_at = ?, acknowledged = 0
                    WHERE id = ?
                    """,
                    (
                        item["severity"],
                        item["measured_value"],
                        item["threshold_value"],
                        item["message"],
                        timestamp,
                        existing["id"],
                    ),
                )
            continue

        cur = conn.execute(
            """
            INSERT INTO fault_records (
                equipment_id, occurred_at, anomaly_type, severity, metric_name,
                measured_value, threshold_value, unit, message, status, acknowledged
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '待處理', 0)
            """,
            (
                equipment_id,
                timestamp,
                item["anomaly_type"],
                item["severity"],
                item["metric_name"],
                item["measured_value"],
                item["threshold_value"],
                item["unit"],
                item["message"],
            ),
        )
        created.append({"id": cur.lastrowid, "equipment_id": equipment_id, **item})
    return created


def _ingest_equipment_reading(
    conn: Any,
    eq_row: Dict[str, Any],
    temp: float,
    vib: float,
    press: float,
    timestamp: Optional[str] = None,
) -> Dict[str, Any]:
    ts = timestamp or _now_str()
    recent = [
        dict(r)
        for r in conn.execute(
            """
            SELECT temperature, vibration, pressure
            FROM telemetry
            WHERE equipment_id = ?
            ORDER BY id DESC LIMIT 8
            """,
            (eq_row["id"],),
        ).fetchall()
    ]
    recent.reverse()

    new_status, health_score, ai_risk_level, anomalies = evaluate_reading(
        eq_row, temp, vib, press, recent
    )

    conn.execute(
        """
        UPDATE equipment
        SET current_temp = ?, current_vib = ?, current_press = ?,
            status = ?, health_score = ?, ai_risk_level = ?, last_updated = ?
        WHERE id = ?
        """,
        (temp, vib, press, new_status, health_score, ai_risk_level, ts, eq_row["id"]),
    )
    conn.execute(
        """
        INSERT INTO telemetry (
            equipment_id, timestamp, temperature, vibration, pressure, health_score, status_snapshot
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (eq_row["id"], ts, temp, vib, press, health_score, new_status),
    )

    created_faults = []
    if eq_row["status"] != "維修中" and anomalies:
        created_faults = _record_anomalies(conn, eq_row["id"], ts, anomalies)

    return {
        "equipment_id": eq_row["id"],
        "status": new_status,
        "health_score": health_score,
        "ai_risk_level": ai_risk_level,
        "temperature": temp,
        "vibration": vib,
        "pressure": press,
        "created_faults": created_faults,
    }


def create_app(db_path: Optional[str] = None) -> Flask:
    app = Flask(__name__)
    resolved_db = db_path or os.environ.get("FABGUARD_DB_PATH", DEFAULT_DB_PATH)
    app.config["DB_PATH"] = resolved_db
    init_db(resolved_db, seed=True)

    @app.route("/")
    def index() -> str:
        return render_template("index.html")

    @app.route("/api/dashboard", methods=["GET"])
    def get_dashboard() -> Any:
        conn = get_connection(app.config["DB_PATH"])
        try:
            equipment_list = [
                dict(r)
                for r in conn.execute("SELECT * FROM equipment ORDER BY id").fetchall()
            ]
            active_alerts = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT f.*, e.name AS equipment_name, e.category, e.location
                    FROM fault_records f
                    JOIN equipment e ON f.equipment_id = e.id
                    WHERE f.status != '已解決'
                    ORDER BY CASE f.severity WHEN '嚴重' THEN 0 ELSE 1 END, f.id DESC
                    """
                ).fetchall()
            ]
            open_maintenance = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT m.*, e.name AS equipment_name
                    FROM maintenance_logs m
                    JOIN equipment e ON m.equipment_id = e.id
                    WHERE m.status != '已完成'
                    ORDER BY m.id DESC
                    """
                ).fetchall()
            ]
            total = len(equipment_list)
            counts = {
                "total": total,
                "normal": sum(1 for e in equipment_list if e["status"] == "正常運作"),
                "warning": sum(1 for e in equipment_list if e["status"] == "預警中"),
                "critical": sum(1 for e in equipment_list if e["status"] == "嚴重故障"),
                "maintenance": sum(1 for e in equipment_list if e["status"] == "維修中"),
                "active_alerts": len(active_alerts),
                "open_maintenance": len(open_maintenance),
                "avg_health": round(
                    sum(e["health_score"] for e in equipment_list) / total, 1
                )
                if total
                else 0.0,
            }
            return jsonify(
                {
                    "summary": counts,
                    "equipment": equipment_list,
                    "active_alerts": active_alerts,
                    "open_maintenance": open_maintenance,
                    "server_time": _now_str(),
                }
            )
        finally:
            conn.close()

    @app.route("/api/equipment", methods=["GET"])
    def list_equipment() -> Any:
        conn = get_connection(app.config["DB_PATH"])
        try:
            rows = [dict(r) for r in conn.execute("SELECT * FROM equipment ORDER BY id").fetchall()]
            return jsonify({"equipment": rows})
        finally:
            conn.close()

    @app.route("/api/equipment/<eq_id>/telemetry", methods=["GET"])
    def get_equipment_telemetry(eq_id: str) -> Any:
        limit = min(max(int(request.args.get("limit", 40)), 5), 200)
        conn = get_connection(app.config["DB_PATH"])
        try:
            eq = conn.execute("SELECT * FROM equipment WHERE id = ?", (eq_id,)).fetchone()
            if not eq:
                return jsonify({"error": f"找不到設備 {eq_id}"}), 404
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT id, timestamp, temperature, vibration, pressure, health_score, status_snapshot
                    FROM telemetry
                    WHERE equipment_id = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (eq_id, limit),
                ).fetchall()
            ]
            rows.reverse()
            return jsonify({"equipment": dict(eq), "telemetry": rows})
        finally:
            conn.close()

    @app.route("/api/equipment/<eq_id>/thresholds", methods=["PUT"])
    def update_thresholds(eq_id: str) -> Any:
        payload = request.get_json(silent=True) or {}
        required = [
            "temp_warn",
            "temp_crit",
            "vib_warn",
            "vib_crit",
            "press_warn_delta",
            "press_crit_delta",
        ]
        try:
            vals = {k: float(payload[k]) for k in required}
        except (KeyError, TypeError, ValueError):
            return jsonify({"error": "門檻參數格式錯誤或缺少必要欄位"}), 400

        if vals["temp_warn"] >= vals["temp_crit"]:
            return jsonify({"error": "溫度預警值必須小於嚴重值"}), 400
        if vals["vib_warn"] >= vals["vib_crit"] or vals["vib_warn"] <= 0:
            return jsonify({"error": "震動預警值必須大於 0 且小於嚴重值"}), 400
        if vals["press_warn_delta"] >= vals["press_crit_delta"] or vals["press_warn_delta"] <= 0:
            return jsonify({"error": "壓力預警容許偏移量必須大於 0 且小於嚴重偏移量"}), 400

        conn = get_connection(app.config["DB_PATH"])
        try:
            eq = conn.execute("SELECT * FROM equipment WHERE id = ?", (eq_id,)).fetchone()
            if not eq:
                return jsonify({"error": f"找不到設備 {eq_id}"}), 404
            conn.execute(
                """
                UPDATE equipment
                SET temp_warn = ?, temp_crit = ?,
                    vib_warn = ?, vib_crit = ?,
                    press_warn_delta = ?, press_crit_delta = ?
                WHERE id = ?
                """,
                (
                    vals["temp_warn"],
                    vals["temp_crit"],
                    vals["vib_warn"],
                    vals["vib_crit"],
                    vals["press_warn_delta"],
                    vals["press_crit_delta"],
                    eq_id,
                ),
            )
            conn.commit()
            updated = dict(conn.execute("SELECT * FROM equipment WHERE id = ?", (eq_id,)).fetchone())
            return jsonify({"equipment": updated, "message": "門檻設定已更新"})
        finally:
            conn.close()

    @app.route("/api/simulate/tick", methods=["POST"])
    def simulate_tick() -> Any:
        conn = get_connection(app.config["DB_PATH"])
        try:
            tools = [dict(r) for r in conn.execute("SELECT * FROM equipment ORDER BY id").fetchall()]
            ts = _now_str()
            results = []
            for eq in tools:
                if eq["status"] == "維修中":
                    results.append({"equipment_id": eq["id"], "skipped": True, "status": "維修中"})
                    continue
                t, v, p = generate_next_reading(eq)
                res = _ingest_equipment_reading(conn, eq, t, v, p, timestamp=ts)
                results.append(res)
            conn.commit()
            return jsonify({"timestamp": ts, "results": results})
        finally:
            conn.close()

    @app.route("/api/simulate/inject", methods=["POST"])
    def simulate_inject() -> Any:
        payload = request.get_json(silent=True) or {}
        eq_id = payload.get("equipment_id")
        fault_type = payload.get("fault_type", "temp")
        severity = payload.get("severity", "預警")
        if fault_type not in ("temp", "vib", "press"):
            return jsonify({"error": "fault_type 必須為 temp, vib 或 press"}), 400
        if severity not in ("預警", "嚴重"):
            return jsonify({"error": "severity 必須為 預警 或 嚴重"}), 400

        conn = get_connection(app.config["DB_PATH"])
        try:
            eq = conn.execute("SELECT * FROM equipment WHERE id = ?", (eq_id,)).fetchone()
            if not eq:
                return jsonify({"error": f"找不到設備 {eq_id}"}), 404
            eq_dict = dict(eq)
            if eq_dict["status"] == "維修中":
                return jsonify({"error": f"設備 {eq_id} 目前維修中，無法注入模擬異常"}), 400

            t, v, p = generate_next_reading(eq_dict, inject_fault=fault_type, severity=severity)
            res = _ingest_equipment_reading(conn, eq_dict, t, v, p)
            conn.commit()
            return jsonify({"result": res, "message": f"已對 {eq_id} 模擬注入異常訊號"})
        finally:
            conn.close()

    @app.route("/api/telemetry/ingest", methods=["POST"])
    def ingest_telemetry() -> Any:
        """External sensor/PLC ingestion endpoint for future hardware integration."""
        payload = request.get_json(silent=True) or {}
        eq_id = payload.get("equipment_id")
        try:
            temp = float(payload["temperature"])
            vib = float(payload["vibration"])
            press = float(payload["pressure"])
        except (KeyError, TypeError, ValueError):
            return jsonify({"error": "請提供有效的 equipment_id, temperature, vibration, pressure"}), 400

        conn = get_connection(app.config["DB_PATH"])
        try:
            eq = conn.execute("SELECT * FROM equipment WHERE id = ?", (eq_id,)).fetchone()
            if not eq:
                return jsonify({"error": f"找不到設備 {eq_id}"}), 404
            res = _ingest_equipment_reading(conn, dict(eq), temp, vib, press)
            conn.commit()
            return jsonify({"result": res}), 201
        finally:
            conn.close()

    @app.route("/api/faults", methods=["GET"])
    def list_faults() -> Any:
        eq_id = request.args.get("equipment_id", "").strip()
        status = request.args.get("status", "").strip()
        severity = request.args.get("severity", "").strip()
        anomaly_type = request.args.get("anomaly_type", "").strip()
        query = request.args.get("q", "").strip()

        clauses = ["1=1"]
        params: List[Any] = []
        if eq_id:
            clauses.append("f.equipment_id = ?")
            params.append(eq_id)
        if status:
            clauses.append("f.status = ?")
            params.append(status)
        if severity:
            clauses.append("f.severity = ?")
            params.append(severity)
        if anomaly_type:
            clauses.append("f.anomaly_type = ?")
            params.append(anomaly_type)
        if query:
            clauses.append("(f.message LIKE ? OR e.name LIKE ? OR f.equipment_id LIKE ?)")
            like = f"%{query}%"
            params.extend([like, like, like])

        sql = f"""
            SELECT f.*, e.name AS equipment_name, e.category
            FROM fault_records f
            JOIN equipment e ON f.equipment_id = e.id
            WHERE {' AND '.join(clauses)}
            ORDER BY f.id DESC
            LIMIT 200
        """
        conn = get_connection(app.config["DB_PATH"])
        try:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
            return jsonify({"faults": rows})
        finally:
            conn.close()

    @app.route("/api/faults/<int:fault_id>/acknowledge", methods=["POST"])
    def acknowledge_fault(fault_id: int) -> Any:
        conn = get_connection(app.config["DB_PATH"])
        try:
            fault = conn.execute("SELECT * FROM fault_records WHERE id = ?", (fault_id,)).fetchone()
            if not fault:
                return jsonify({"error": "找不到該筆異常紀錄"}), 404
            conn.execute("UPDATE fault_records SET acknowledged = 1 WHERE id = ?", (fault_id,))
            conn.commit()
            return jsonify({"message": "警報已確認"})
        finally:
            conn.close()

    @app.route("/api/maintenance", methods=["GET"])
    def list_maintenance() -> Any:
        status = request.args.get("status", "").strip()
        eq_id = request.args.get("equipment_id", "").strip()
        clauses = ["1=1"]
        params: List[Any] = []
        if status:
            clauses.append("m.status = ?")
            params.append(status)
        if eq_id:
            clauses.append("m.equipment_id = ?")
            params.append(eq_id)

        sql = f"""
            SELECT m.*, e.name AS equipment_name, e.category,
                   f.anomaly_type, f.severity, f.occurred_at AS fault_occurred_at
            FROM maintenance_logs m
            JOIN equipment e ON m.equipment_id = e.id
            LEFT JOIN fault_records f ON m.fault_id = f.id
            WHERE {' AND '.join(clauses)}
            ORDER BY m.id DESC
            LIMIT 200
        """
        conn = get_connection(app.config["DB_PATH"])
        try:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
            return jsonify({"maintenance": rows})
        finally:
            conn.close()

    @app.route("/api/maintenance", methods=["POST"])
    def create_maintenance() -> Any:
        payload = request.get_json(silent=True) or {}
        eq_id = (payload.get("equipment_id") or "").strip()
        engineer = (payload.get("engineer") or "").strip()
        fault_cause = (payload.get("fault_cause") or "").strip()
        repair_action = (payload.get("repair_action") or "").strip()
        notes = (payload.get("notes") or "").strip()
        status = payload.get("status", "進行中")
        fault_id = payload.get("fault_id")

        if not eq_id or not engineer or not fault_cause or not repair_action:
            return jsonify({"error": "設備編號、工程師、故障原因與維修方式為必填欄位"}), 400
        if status not in ("進行中", "已完成"):
            return jsonify({"error": "維修狀態必須為 進行中 或 已完成"}), 400

        try:
            downtime_minutes = max(0, int(payload.get("downtime_minutes", 0)))
        except (TypeError, ValueError):
            return jsonify({"error": "停機時間必須為非負整數"}), 400

        now_str = _now_str()
        completed_at = now_str if status == "已完成" else None

        conn = get_connection(app.config["DB_PATH"])
        try:
            eq = conn.execute("SELECT * FROM equipment WHERE id = ?", (eq_id,)).fetchone()
            if not eq:
                return jsonify({"error": f"找不到設備 {eq_id}"}), 404

            if fault_id is not None:
                fault = conn.execute(
                    "SELECT id FROM fault_records WHERE id = ? AND equipment_id = ?",
                    (fault_id, eq_id),
                ).fetchone()
                if not fault:
                    return jsonify({"error": "關聯的故障紀錄不存在或不屬於該設備"}), 400

            cur = conn.execute(
                """
                INSERT INTO maintenance_logs (
                    fault_id, equipment_id, engineer, fault_cause, repair_action,
                    downtime_minutes, status, notes, started_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fault_id,
                    eq_id,
                    engineer,
                    fault_cause,
                    repair_action,
                    downtime_minutes,
                    status,
                    notes,
                    now_str,
                    completed_at,
                ),
            )
            log_id = cur.lastrowid

            if status == "進行中":
                conn.execute(
                    "UPDATE equipment SET status = '維修中', last_updated = ? WHERE id = ?",
                    (now_str, eq_id),
                )
                if fault_id is not None:
                    conn.execute(
                        "UPDATE fault_records SET status = '維修中', acknowledged = 1 WHERE id = ?",
                        (fault_id,),
                    )
            else:
                _finalize_repair_side_effects(conn, eq, fault_id, now_str)

            conn.commit()
            created = dict(
                conn.execute("SELECT * FROM maintenance_logs WHERE id = ?", (log_id,)).fetchone()
            )
            return jsonify({"maintenance": created, "message": "維修工單已建立"}), 201
        finally:
            conn.close()

    @app.route("/api/maintenance/<int:log_id>", methods=["PATCH"])
    def update_maintenance(log_id: int) -> Any:
        payload = request.get_json(silent=True) or {}
        conn = get_connection(app.config["DB_PATH"])
        try:
            existing = conn.execute(
                "SELECT * FROM maintenance_logs WHERE id = ?", (log_id,)
            ).fetchone()
            if not existing:
                return jsonify({"error": "找不到該筆維修工單"}), 404

            fault_cause = (payload.get("fault_cause") or existing["fault_cause"]).strip()
            repair_action = (payload.get("repair_action") or existing["repair_action"]).strip()
            engineer = (payload.get("engineer") or existing["engineer"]).strip()
            notes = payload.get("notes", existing["notes"])
            status = payload.get("status", existing["status"])
            if status not in ("進行中", "已完成"):
                return jsonify({"error": "維修狀態必須為 進行中 或 已完成"}), 400

            try:
                downtime = max(
                    0, int(payload.get("downtime_minutes", existing["downtime_minutes"]))
                )
            except (TypeError, ValueError):
                return jsonify({"error": "停機時間必須為非負整數"}), 400

            now_str = _now_str()
            completed_at = existing["completed_at"]
            if status == "已完成" and not completed_at:
                completed_at = now_str
            elif status == "進行中":
                completed_at = None

            conn.execute(
                """
                UPDATE maintenance_logs
                SET engineer = ?, fault_cause = ?, repair_action = ?,
                    downtime_minutes = ?, status = ?, notes = ?, completed_at = ?
                WHERE id = ?
                """,
                (
                    engineer,
                    fault_cause,
                    repair_action,
                    downtime,
                    status,
                    notes,
                    completed_at,
                    log_id,
                ),
            )

            eq = conn.execute(
                "SELECT * FROM equipment WHERE id = ?", (existing["equipment_id"],)
            ).fetchone()

            if status == "已完成":
                _finalize_repair_side_effects(conn, eq, existing["fault_id"], now_str)
            else:
                conn.execute(
                    "UPDATE equipment SET status = '維修中', last_updated = ? WHERE id = ?",
                    (now_str, existing["equipment_id"]),
                )

            conn.commit()
            updated = dict(
                conn.execute("SELECT * FROM maintenance_logs WHERE id = ?", (log_id,)).fetchone()
            )
            return jsonify({"maintenance": updated, "message": "維修工單已更新"})
        finally:
            conn.close()

    @app.route("/api/analytics", methods=["GET"])
    def get_analytics() -> Any:
        conn = get_connection(app.config["DB_PATH"])
        try:
            by_equipment = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT e.id AS equipment_id, e.name AS equipment_name, e.category,
                           COUNT(f.id) AS fault_count,
                           COALESCE((
                               SELECT SUM(m.downtime_minutes)
                               FROM maintenance_logs m
                               WHERE m.equipment_id = e.id
                           ), 0) AS total_downtime
                    FROM equipment e
                    LEFT JOIN fault_records f ON e.id = f.equipment_id
                    GROUP BY e.id, e.name, e.category
                    ORDER BY fault_count DESC, total_downtime DESC
                    """
                ).fetchall()
            ]

            by_type = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT anomaly_type, COUNT(*) AS count
                    FROM fault_records
                    GROUP BY anomaly_type
                    ORDER BY count DESC
                    """
                ).fetchall()
            ]

            by_severity = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT severity, COUNT(*) AS count
                    FROM fault_records
                    GROUP BY severity
                    """
                ).fetchall()
            ]

            maint_stats = conn.execute(
                """
                SELECT COUNT(*) AS total_logs,
                       SUM(CASE WHEN status = '已完成' THEN 1 ELSE 0 END) AS completed_logs,
                       COALESCE(SUM(downtime_minutes), 0) AS total_downtime,
                       COALESCE(AVG(CASE WHEN status = '已完成' THEN downtime_minutes END), 0) AS avg_mttr
                FROM maintenance_logs
                """
            ).fetchone()

            total_faults = conn.execute("SELECT COUNT(*) FROM fault_records").fetchone()[0]
            unresolved_faults = conn.execute(
                "SELECT COUNT(*) FROM fault_records WHERE status != '已解決'"
            ).fetchone()[0]

            insights = _build_analytics_insights(by_equipment, by_type, maint_stats)

            return jsonify(
                {
                    "kpis": {
                        "total_faults": total_faults,
                        "unresolved_faults": unresolved_faults,
                        "total_downtime_minutes": int(maint_stats["total_downtime"] or 0),
                        "avg_mttr_minutes": round(float(maint_stats["avg_mttr"] or 0.0), 1),
                        "completed_repairs": int(maint_stats["completed_logs"] or 0),
                    },
                    "by_equipment": by_equipment,
                    "by_type": by_type,
                    "by_severity": by_severity,
                    "insights": insights,
                }
            )
        finally:
            conn.close()

    return app


def _finalize_repair_side_effects(
    conn: Any, eq_row: Any, fault_id: Optional[int], now_str: str
) -> None:
    """Resolve linked fault (or open faults if completing general maintenance) and restore tool health."""
    eq_id = eq_row["id"]
    if fault_id is not None:
        conn.execute(
            """
            UPDATE fault_records
            SET status = '已解決', acknowledged = 1, resolved_at = ?
            WHERE id = ?
            """,
            (now_str, fault_id),
        )
    else:
        conn.execute(
            """
            UPDATE fault_records
            SET status = '已解決', acknowledged = 1, resolved_at = ?
            WHERE equipment_id = ? AND status != '已解決'
            """,
            (now_str, eq_id),
        )

    remaining_open = conn.execute(
        "SELECT COUNT(*) FROM fault_records WHERE equipment_id = ? AND status != '已解決'",
        (eq_id,),
    ).fetchone()[0]

    remaining_maint = conn.execute(
        "SELECT COUNT(*) FROM maintenance_logs WHERE equipment_id = ? AND status != '已完成'",
        (eq_id,),
    ).fetchone()[0]

    if remaining_maint == 0 and remaining_open == 0:
        conn.execute(
            """
            UPDATE equipment
            SET status = '正常運作',
                current_temp = temp_nominal,
                current_vib = vib_nominal,
                current_press = press_nominal,
                health_score = 97.5,
                ai_risk_level = '低風險',
                last_updated = ?
            WHERE id = ?
            """,
            (now_str, eq_id),
        )
        conn.execute(
            """
            INSERT INTO telemetry (
                equipment_id, timestamp, temperature, vibration, pressure, health_score, status_snapshot
            ) VALUES (?, ?, ?, ?, ?, 97.5, '正常運作')
            """,
            (
                eq_id,
                now_str,
                eq_row["temp_nominal"],
                eq_row["vib_nominal"],
                eq_row["press_nominal"],
            ),
        )


def _build_analytics_insights(
    by_equipment: List[Dict[str, Any]],
    by_type: List[Dict[str, Any]],
    maint_stats: Any,
) -> List[str]:
    insights: List[str] = []
    if by_equipment and by_equipment[0]["fault_count"] > 0:
        top_eq = by_equipment[0]
        insights.append(
            f"高風險焦點設備：{top_eq['equipment_name']} ({top_eq['equipment_id']}) "
            f"累計異常 {top_eq['fault_count']} 次、停機 {top_eq['total_downtime']} 分鐘，建議縮短預防保養週期。"
        )
    if by_type:
        top_type = by_type[0]
        insights.append(
            f"最常見異常類型為「{top_type['anomaly_type']}」（共 {top_type['count']} 次），"
            f"建議針對相關感測器與迴路建立優先點檢清單。"
        )
    avg_mttr = float(maint_stats["avg_mttr"] or 0.0)
    if avg_mttr > 0:
        insights.append(
            f"目前平均修復時間 (MTTR) 為 {avg_mttr:.1f} 分鐘；透過故障原因與歷史紀錄集中管理，可持續加速異常排查。"
        )
    return insights


if __name__ == "__main__":
    application = create_app()
    port = int(os.environ.get("PORT", 5000))
    application.run(host="127.0.0.1", port=port, debug=False)
