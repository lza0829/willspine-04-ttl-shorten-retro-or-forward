from __future__ import annotations
from datetime import datetime, timedelta, timezone
from app.db import db, init_schema


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ago(sec: int) -> str:
    t = datetime.now(timezone.utc) - timedelta(seconds=sec)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_if_empty() -> None:
    with db() as conn:
        init_schema(conn)
        n = conn.execute("SELECT COUNT(*) AS c FROM devices").fetchone()["c"]
        if n:
            return
        t = now()
        conn.executemany(
            "INSERT INTO devices(id, name, site, active) VALUES (?,?,?,?)",
            [
                (1, "边端甲", "仓东", "是"),
                (2, "边端乙", "仓西", "是"),
                (3, "边端丙", "仓北", "是"),
            ],
        )
        conn.execute(
            "INSERT INTO policy(id, ttl_sec, auto_fire, void_on_reconnect, shorten_scope, freeze) "
            "VALUES (1, 86400, '是', '否', '回溯', '否')"
        )
        # 每端一份存活秒 + 改短推进作用域。甲先宽秒 86400；乙保持宽秒做旁证；丙秒数不同，供 pack2 复核
        for dev, ttl in ((1, 86400), (2, 86400), (3, 43200)):
            conn.execute(
                "INSERT INTO device_policy(device_id, ttl_sec, shorten_scope, ttl_changed_at) VALUES (?,?,?,?)",
                (dev, ttl, "回溯", "1970-01-01T00:00:00Z"),
            )
        conn.execute(
            "INSERT INTO sessions(id, device_id, client_id, state, attached_will_id, opened_at) VALUES (1, 1, 'cli-jia-01', '在线', NULL, ?)",
            (ago(1800),),
        )
        conn.execute(
            "INSERT INTO sessions(id, device_id, client_id, state, attached_will_id, opened_at) VALUES (2, 2, 'cli-yi-01', '在线', NULL, ?)",
            (ago(1800),),
        )
        # 甲另备一个空在线会话，供钉 w-short-new；避免动旧会话的二次附着
        conn.execute(
            "INSERT INTO sessions(id, device_id, client_id, state, attached_will_id, opened_at) VALUES (3, 1, 'cli-jia-new', '在线', NULL, ?)",
            (t,),
        )
        conn.execute(
            "INSERT INTO sessions(id, device_id, client_id, state, attached_will_id, opened_at) VALUES (4, 3, 'cli-bing-01', '在线', NULL, ?)",
            (ago(1800),),
        )
        # 旧遗言：附着在改短之前，距今 3600 秒。旧尺 86400 未超龄；改短到 3600 秒以下，从附着起点重算即超龄。
        conn.execute(
            "INSERT INTO wills(id, device_id, session_id, topic, payload, qos, retain, state, ttl_snap, at) "
            "VALUES (1, 1, 1, 'w-short-old', 'old-jia', 1, '否', '已附着', 86400, ?)",
            (ago(3600),),
        )
        # 旁证：乙的宽秒遗言，任何时候都不该被甲的改短拖下水
        conn.execute(
            "INSERT INTO wills(id, device_id, session_id, topic, payload, qos, retain, state, ttl_snap, at) "
            "VALUES (2, 2, 2, 'wide-eth', 'wide-yi', 1, '否', '已附着', 86400, ?)",
            (ago(3600),),
        )
        # pack2 旧遗言：同样改短前附着；丙初秒 43200（与甲 86400 不同），用更短秒再核，结论不得翻面
        conn.execute(
            "INSERT INTO wills(id, device_id, session_id, topic, payload, qos, retain, state, ttl_snap, at) "
            "VALUES (3, 3, 4, 'short-old-pack2', 'old-bing', 1, '否', '已附着', 43200, ?)",
            (ago(3600),),
        )
        conn.execute("UPDATE sessions SET attached_will_id=1 WHERE id=1")
        conn.execute("UPDATE sessions SET attached_will_id=2 WHERE id=2")
        conn.execute("UPDATE sessions SET attached_will_id=3 WHERE id=4")
        conn.execute(
            "INSERT INTO verify_proj(id, device_id, kind, projection, at) VALUES (1, 1, '会话册', '甲在线且旧遗言可推进', ?)",
            (t,),
        )
        conn.executemany(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            [
                (1, "种子", "甲:会话1钉 w-short-old(秒86400,附着距今3600秒);会话3空备钉 w-short-new", t),
                (2, "种子", "乙:会话2钉 wide-eth(秒86400)", t),
                (3, "种子", "丙:会话4钉 short-old-pack2(秒43200,附着距今3600秒)", t),
            ],
        )

