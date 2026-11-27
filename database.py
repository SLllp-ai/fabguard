import os
import random
import sqlite3
from datetime import datetime, timedelta

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fabguard.db")


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Create a SQLite connection with Row factory and foreign keys enabled."""
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str = DEFAULT_DB_PATH, seed: bool = True) -> None:
    """Initialize SQLite tables and optionally seed initial fab equipment and history."""
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS equipment (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                location TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT '正常運作',
                temp_unit TEXT NOT NULL DEFAULT '°C',
                vib_unit TEXT NOT NULL DEFAULT 'mm/s',
                press_unit TEXT NOT NULL DEFAULT 'kPa',
                temp_nominal REAL NOT NULL,
                temp_warn REAL NOT NULL,
                temp_crit REAL NOT NULL,
                vib_nominal REAL NOT NULL,
                vib_warn REAL NOT NULL,
                vib_crit REAL NOT NULL,
                press_nominal REAL NOT NULL,
                press_warn_delta REAL NOT NULL,
                press_crit_delta REAL NOT NULL,
                current_temp REAL NOT NULL,
                current_vib REAL NOT NULL,
                current_press REAL NOT NULL,
                health_score REAL NOT NULL DEFAULT 100.0,
                ai_risk_level TEXT NOT NULL DEFAULT '低風險',
                last_updated TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS telemetry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                equipment_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                temperature REAL NOT NULL,
                vibration REAL NOT NULL,
                pressure REAL NOT NULL,
                health_score REAL NOT NULL,
                status_snapshot TEXT NOT NULL,
                FOREIGN KEY (equipment_id) REFERENCES equipment(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_telemetry_eq_ts
                ON telemetry(equipment_id, id DESC);

            CREATE TABLE IF NOT EXISTS fault_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                equipment_id TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                anomaly_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                metric_name TEXT NOT NULL,
                measured_value REAL NOT NULL,
                threshold_value REAL NOT NULL,
                unit TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT '待處理',
                acknowledged INTEGER NOT NULL DEFAULT 0,
                resolved_at TEXT,
                FOREIGN KEY (equipment_id) REFERENCES equipment(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS maintenance_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fault_id INTEGER,
                equipment_id TEXT NOT NULL,
                engineer TEXT NOT NULL,
                fault_cause TEXT NOT NULL,
                repair_action TEXT NOT NULL,
                downtime_minutes INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT '進行中',
                notes TEXT NOT NULL DEFAULT '',
                started_at TEXT NOT NULL,
                completed_at TEXT,
                FOREIGN KEY (fault_id) REFERENCES fault_records(id) ON DELETE SET NULL,
                FOREIGN KEY (equipment_id) REFERENCES equipment(id) ON DELETE CASCADE
            );
            """
        )
        conn.commit()
        if seed:
            count = conn.execute("SELECT COUNT(*) FROM equipment").fetchone()[0]
            if count == 0:
                _seed_initial_data(conn)
    finally:
        conn.close()


def _fmt_dt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _seed_initial_data(conn: sqlite3.Connection) -> None:
    """Populate realistic semiconductor fab equipment, telemetry history, faults, and maintenance logs."""
    rng = random.Random(42)
    now = datetime.now().replace(microsecond=0)

    tools = [
        {
            "id": "LITHO-01",
            "name": "EUV 極紫外光曝光機 #1",
            "category": "曝光機",
            "location": "FAB-1 / Bay A1",
            "status": "正常運作",
            "temp_unit": "°C",
            "vib_unit": "mm/s",
            "press_unit": "kPa",
            "temp_nominal": 22.0,
            "temp_warn": 24.0,
            "temp_crit": 26.5,
            "vib_nominal": 0.40,
            "vib_warn": 1.10,
            "vib_crit": 1.80,
            "press_nominal": 101.3,
            "press_warn_delta": 2.0,
            "press_crit_delta": 4.5,
            "health_score": 96.5,
            "ai_risk_level": "低風險",
        },
        {
            "id": "ETCH-01",
            "name": "ICP 電漿蝕刻機 #1",
            "category": "蝕刻機",
            "location": "FAB-1 / Bay B1",
            "status": "預警中",
            "temp_unit": "°C",
            "vib_unit": "mm/s",
            "press_unit": "mTorr",
            "temp_nominal": 65.0,
            "temp_warn": 75.0,
            "temp_crit": 85.0,
            "vib_nominal": 0.80,
            "vib_warn": 2.00,
            "vib_crit": 3.40,
            "press_nominal": 15.0,
            "press_warn_delta": 3.0,
            "press_crit_delta": 6.0,
            "health_score": 71.2,
            "ai_risk_level": "高風險",
        },
        {
            "id": "ETCH-02",
            "name": "CCP 介電質蝕刻機 #2",
            "category": "蝕刻機",
            "location": "FAB-1 / Bay B2",
            "status": "正常運作",
            "temp_unit": "°C",
            "vib_unit": "mm/s",
            "press_unit": "mTorr",
            "temp_nominal": 60.0,
            "temp_warn": 72.0,
            "temp_crit": 82.0,
            "vib_nominal": 0.75,
            "vib_warn": 1.80,
            "vib_crit": 3.00,
            "press_nominal": 20.0,
            "press_warn_delta": 3.5,
            "press_crit_delta": 7.0,
            "health_score": 94.0,
            "ai_risk_level": "低風險",
        },
        {
            "id": "CVD-01",
            "name": "PECVD 薄膜沉積系統",
            "category": "薄膜沉積設備",
            "location": "FAB-1 / Bay C1",
            "status": "正常運作",
            "temp_unit": "°C",
            "vib_unit": "mm/s",
            "press_unit": "Torr",
            "temp_nominal": 380.0,
            "temp_warn": 402.0,
            "temp_crit": 420.0,
            "vib_nominal": 0.65,
            "vib_warn": 1.60,
            "vib_crit": 2.80,
            "press_nominal": 4.5,
            "press_warn_delta": 0.7,
            "press_crit_delta": 1.4,
            "health_score": 92.8,
            "ai_risk_level": "低風險",
        },
        {
            "id": "PVD-01",
            "name": "高真空濺鍍沉積機",
            "category": "薄膜沉積設備",
            "location": "FAB-1 / Bay C2",
            "status": "正常運作",
            "temp_unit": "°C",
            "vib_unit": "mm/s",
            "press_unit": "mTorr",
            "temp_nominal": 180.0,
            "temp_warn": 205.0,
            "temp_crit": 225.0,
            "vib_nominal": 0.60,
            "vib_warn": 1.50,
            "vib_crit": 2.60,
            "press_nominal": 2.2,
            "press_warn_delta": 0.5,
            "press_crit_delta": 1.0,
            "health_score": 95.1,
            "ai_risk_level": "低風險",
        },
        {
            "id": "INSP-01",
            "name": "晶圓缺陷光學檢測機",
            "category": "檢測設備",
            "location": "FAB-1 / Bay D1",
            "status": "正常運作",
            "temp_unit": "°C",
            "vib_unit": "mm/s",
            "press_unit": "kPa",
            "temp_nominal": 23.0,
            "temp_warn": 25.0,
            "temp_crit": 27.5,
            "vib_nominal": 0.25,
            "vib_warn": 0.70,
            "vib_crit": 1.20,
            "press_nominal": 101.3,
            "press_warn_delta": 1.5,
            "press_crit_delta": 3.0,
            "health_score": 98.0,
            "ai_risk_level": "低風險",
        },
    ]

    for tool in tools:
        points = 20
        last_temp = tool["temp_nominal"]
        last_vib = tool["vib_nominal"]
        last_press = tool["press_nominal"]

        telemetry_rows = []
        for idx in range(points):
            ts = _fmt_dt(now - timedelta(minutes=(points - 1 - idx) * 2))
            if tool["id"] == "ETCH-01":
                # Simulate gradual upward temperature drift into warning state
                drift = max(0.0, (idx - 8) * 1.15)
                temp = round(tool["temp_nominal"] + drift + rng.uniform(-0.4, 0.5), 2)
                vib = round(max(0.1, tool["vib_nominal"] + rng.uniform(-0.08, 0.12)), 2)
                press = round(tool["press_nominal"] + rng.uniform(-0.35, 0.35), 2)
                snap_status = "預警中" if temp >= tool["temp_warn"] else "正常運作"
                snap_health = max(65.0, round(95.0 - max(0.0, (temp - tool["temp_nominal"]) * 1.8), 1))
            else:
                temp = round(tool["temp_nominal"] + rng.uniform(-0.4, 0.4), 2)
                vib = round(max(0.05, tool["vib_nominal"] + rng.uniform(-0.06, 0.08)), 2)
                press = round(tool["press_nominal"] + rng.uniform(-0.2, 0.2), 2)
                snap_status = "正常運作"
                snap_health = round(rng.uniform(92.0, 99.0), 1)

            last_temp, last_vib, last_press = temp, vib, press
            telemetry_rows.append(
                (tool["id"], ts, temp, vib, press, snap_health, snap_status)
            )

        conn.execute(
            """
            INSERT INTO equipment (
                id, name, category, location, status,
                temp_unit, vib_unit, press_unit,
                temp_nominal, temp_warn, temp_crit,
                vib_nominal, vib_warn, vib_crit,
                press_nominal, press_warn_delta, press_crit_delta,
                current_temp, current_vib, current_press,
                health_score, ai_risk_level, last_updated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tool["id"],
                tool["name"],
                tool["category"],
                tool["location"],
                tool["status"],
                tool["temp_unit"],
                tool["vib_unit"],
                tool["press_unit"],
                tool["temp_nominal"],
                tool["temp_warn"],
                tool["temp_crit"],
                tool["vib_nominal"],
                tool["vib_warn"],
                tool["vib_crit"],
                tool["press_nominal"],
                tool["press_warn_delta"],
                tool["press_crit_delta"],
                last_temp,
                last_vib,
                last_press,
                tool["health_score"],
                tool["ai_risk_level"],
                _fmt_dt(now),
            ),
        )
        conn.executemany(
            """
            INSERT INTO telemetry (
                equipment_id, timestamp, temperature, vibration, pressure, health_score, status_snapshot
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            telemetry_rows,
        )

    # Seed historical resolved faults + 1 active warning fault for ETCH-01
    historical_faults = [
        (
            "ETCH-01",
            _fmt_dt(now - timedelta(days=5, hours=3)),
            "溫度過高",
            "嚴重",
            "溫度",
            87.4,
            85.0,
            "°C",
            "腔體溫度超過嚴重上限 (87.4°C > 85.0°C)，冷卻循環效率下降",
            "已解決",
            1,
            _fmt_dt(now - timedelta(days=5, hours=1, minutes=35)),
        ),
        (
            "CVD-01",
            _fmt_dt(now - timedelta(days=4, hours=6)),
            "壓力不穩定",
            "嚴重",
            "壓力",
            6.1,
            5.9,
            "Torr",
            "反應腔壓力偏移超過臨界值 (6.1 Torr，基準 4.5±1.4 Torr)",
            "已解決",
            1,
            _fmt_dt(now - timedelta(days=4, hours=4, minutes=20)),
        ),
        (
            "LITHO-01",
            _fmt_dt(now - timedelta(days=3, hours=2)),
            "震動異常",
            "預警",
            "震動",
            1.28,
            1.10,
            "mm/s",
            "晶圓載台微震動超過預警門檻 (1.28 mm/s > 1.10 mm/s)",
            "已解決",
            1,
            _fmt_dt(now - timedelta(days=3, hours=1, minutes=10)),
        ),
        (
            "PVD-01",
            _fmt_dt(now - timedelta(days=2, hours=8)),
            "壓力不穩定",
            "預警",
            "壓力",
            2.82,
            2.70,
            "mTorr",
            "高真空腔體壓力波動異常 (2.82 mTorr，基準 2.2±0.5 mTorr)",
            "已解決",
            1,
            _fmt_dt(now - timedelta(days=2, hours=6, minutes=45)),
        ),
        (
            "ETCH-02",
            _fmt_dt(now - timedelta(days=1, hours=11)),
            "震動異常",
            "嚴重",
            "震動",
            3.35,
            3.00,
            "mm/s",
            "渦輪分子幫浦震動劇烈超過臨界值 (3.35 mm/s > 3.00 mm/s)",
            "已解決",
            1,
            _fmt_dt(now - timedelta(days=1, hours=8, minutes=40)),
        ),
        (
            "CVD-01",
            _fmt_dt(now - timedelta(hours=14)),
            "溫度過高",
            "預警",
            "溫度",
            406.8,
            402.0,
            "°C",
            "加熱器溫控區出現過沖預警 (406.8°C > 402.0°C)",
            "已解決",
            1,
            _fmt_dt(now - timedelta(hours=12, minutes=50)),
        ),
        (
            "ETCH-01",
            _fmt_dt(now - timedelta(minutes=2)),
            "溫度過高",
            "預警",
            "溫度",
            77.8,
            75.0,
            "°C",
            "腔體溫度持續上升並超過預警門檻 (77.8°C > 75.0°C)，建議安排巡檢",
            "待處理",
            0,
            None,
        ),
    ]

    conn.executemany(
        """
        INSERT INTO fault_records (
            equipment_id, occurred_at, anomaly_type, severity, metric_name,
            measured_value, threshold_value, unit, message, status, acknowledged, resolved_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        historical_faults,
    )

    maintenance_seed = [
        (
            1,
            "ETCH-01",
            "陳志豪",
            "冰水機冷卻迴路過濾網堵塞，造成散熱不足",
            "清潔冷卻迴路濾網並重新校正 Chiller 流量閥",
            85,
            "已完成",
            "已完成溫升壓力測試，溫度穩定維持於 65°C",
            _fmt_dt(now - timedelta(days=5, hours=2, minutes=55)),
            _fmt_dt(now - timedelta(days=5, hours=1, minutes=35)),
        ),
        (
            2,
            "CVD-01",
            "林佳穎",
            "節流閥 (Throttle Valve) 積碳導致腔壓控制反應遲滯",
            "拆卸清潔節流閥密封環並執行 APC 壓力迴路校準",
            100,
            "已完成",
            "建議每兩週定期檢查一次閥門積碳狀態",
            _fmt_dt(now - timedelta(days=4, hours=5, minutes=50)),
            _fmt_dt(now - timedelta(days=4, hours=4, minutes=20)),
        ),
        (
            3,
            "LITHO-01",
            "張家瑋",
            "主動氣浮避震器氣壓微幅偏移",
            "重新校正避震模組氣壓並執行曝光平台水平測試",
            50,
            "已完成",
            "震動值已恢復至 0.40 mm/s 以下",
            _fmt_dt(now - timedelta(days=3, hours=1, minutes=55)),
            _fmt_dt(now - timedelta(days=3, hours=1, minutes=10)),
        ),
        (
            4,
            "PVD-01",
            "黃柏翰",
            "質量流量控制器 (MFC) 零點漂移",
            "執行 Ar 氣體 MFC 歸零與氦氣測漏驗證",
            75,
            "已完成",
            "測漏率符合製程規格 (< 1e-9 Torr·L/s)",
            _fmt_dt(now - timedelta(days=2, hours=7, minutes=55)),
            _fmt_dt(now - timedelta(days=2, hours=6, minutes=45)),
        ),
        (
            5,
            "ETCH-02",
            "陳志豪",
            "渦輪分子幫浦 (TMP) 軸承老化磨損",
            "更換備品渦輪分子幫浦並執行轉子動平衡驗證",
            140,
            "已完成",
            "已納入預防保養排程，追蹤震動趨勢",
            _fmt_dt(now - timedelta(days=1, hours=10, minutes=50)),
            _fmt_dt(now - timedelta(days=1, hours=8, minutes=40)),
        ),
        (
            6,
            "CVD-01",
            "林佳穎",
            "PID 溫控參數與熱電偶接觸電阻偏移",
            "鎖緊熱電偶接頭並微調區域 PID 增益參數",
            70,
            "已完成",
            "升溫曲線恢復平穩",
            _fmt_dt(now - timedelta(hours=13, minutes=55)),
            _fmt_dt(now - timedelta(hours=12, minutes=50)),
        ),
    ]

    conn.executemany(
        """
        INSERT INTO maintenance_logs (
            fault_id, equipment_id, engineer, fault_cause, repair_action,
            downtime_minutes, status, notes, started_at, completed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        maintenance_seed,
    )
    conn.commit()
