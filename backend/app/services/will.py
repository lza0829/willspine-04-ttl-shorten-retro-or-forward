from __future__ import annotations
from datetime import datetime, timezone
from app.db import db
from app.services.common import now, row, rows

# 改短推进作用域只许两档：
#   回溯   —— 保存新秒后，连同附着更早的旧遗言一起按新秒重算；旧遗言若因此超龄，立刻失去可推进资格
#   只管此后 —— 保存前钉上的遗言沿用附着时旧秒；只有附着时刻晚于本次保存的遗言才吃新秒
SHORTEN_RETRO = "回溯"
SHORTEN_FORWARD = "只管此后"
SHORTEN_SCOPES = (SHORTEN_RETRO, SHORTEN_FORWARD)
DEFAULT_TTL = 3600

PROGRESS_OK = "可推进"
PROGRESS_EXPIRED = "已超龄不可推进"


def _at(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _device_policy(conn, device_id: int) -> dict:
    """每端一份存活秒与改短推进作用域；甲改短不得动乙。"""
    dp = conn.execute(
        "SELECT * FROM device_policy WHERE device_id=?", (device_id,)
    ).fetchone()
    if dp is not None:
        return row(dp)
    pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
    ttl = pol.get("ttl_sec", DEFAULT_TTL)
    scope = pol.get("shorten_scope", SHORTEN_RETRO)
    if scope not in SHORTEN_SCOPES:
        scope = SHORTEN_RETRO
    conn.execute(
        "INSERT OR IGNORE INTO device_policy(device_id, ttl_sec, shorten_scope, ttl_changed_at) "
        "VALUES (?,?,?,?)",
        (device_id, ttl, scope, "1970-01-01T00:00:00Z"),
    )
    return {
        "device_id": device_id,
        "ttl_sec": ttl,
        "shorten_scope": scope,
        "ttl_changed_at": "1970-01-01T00:00:00Z",
    }


def _applicable_ttl(conn, will: dict) -> tuple[int, str]:
    """这笔遗言按哪把尺子量。

    回溯：全按本端当前秒重算（旧遗言也会被新秒追上）。
    只管此后：按附着那一刻存下的秒；保存之后才附着的遗言，其快照本身就是新秒。
    """
    dp = _device_policy(conn, will["device_id"])
    snap = int(will.get("ttl_snap") or 0)
    if dp["shorten_scope"] == SHORTEN_RETRO:
        return int(dp["ttl_sec"]), "回溯重算"
    if snap:
        return snap, "附着时秒（只管此后）"
    return int(dp["ttl_sec"]), "当前秒（无快照兜底）"


def _will_advance(conn, will: dict) -> dict:
    """遗言可推进资格，保存后按作用域当场可核。年龄从附着起点算。"""
    ttl, ruler = _applicable_ttl(conn, will)
    at = _at(will.get("at"))
    cur = datetime.now(timezone.utc)
    age = max(0, int((cur - at).total_seconds())) if at else 0
    ok = age < ttl
    return {
        "可推进": "是" if ok else "否",
        "可推进旁读": PROGRESS_OK if ok else PROGRESS_EXPIRED,
        "适用秒": ttl,
        "已存秒": int(will.get("ttl_snap") or 0),
        "尺子": ruler,
        "附着秒龄": age,
        "附着时刻": will.get("at"),
    }


def overview(device_id: int = 1) -> dict:
    with db() as conn:
        d = row(conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone())
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        dp = _device_policy(conn, device_id)
        online = conn.execute(
            "SELECT COUNT(*) AS c FROM sessions WHERE device_id=? AND state='在线'",
            (device_id,),
        ).fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) AS c FROM deliveries WHERE device_id=? AND state='待投'",
            (device_id,),
        ).fetchone()["c"]
        wills = conn.execute(
            "SELECT COUNT(*) AS c FROM wills WHERE device_id=? AND state='已附着'",
            (device_id,),
        ).fetchone()["c"]
        return {
            "端": d,
            "规钉": pol,
            "端规钉": dp,
            "在线会话": online,
            "待投条数": pending,
            "附着遗言": wills,
        }


def list_devices() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM devices ORDER BY id").fetchall())


def list_sessions(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT 60").fetchall())
        return rows(
            conn.execute(
                "SELECT * FROM sessions WHERE device_id=? ORDER BY id DESC LIMIT 60",
                (device_id,),
            ).fetchall()
        )


def open_session(device_id: int, client_id: str) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒开", "说明": "规钉冻结中"}
        cur = conn.execute(
            "INSERT INTO sessions(device_id, client_id, state, attached_will_id, opened_at) VALUES (?,?,?,?,?)",
            (device_id, client_id, "在线", None, now()),
        )
        sid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (device_id, "开会话", f"{client_id}#{sid}", now()),
        )
        return row(conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone())


def list_wills(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            ws = rows(conn.execute("SELECT * FROM wills ORDER BY id DESC LIMIT 60").fetchall())
        else:
            ws = rows(
                conn.execute(
                    "SELECT * FROM wills WHERE device_id=? ORDER BY id DESC LIMIT 60",
                    (device_id,),
                ).fetchall()
            )
        # 遗言格可推进旁读：改短保存后当场可核，不代替投递廊冲投
        for w in ws:
            w.update(_will_advance(conn, w))
        return ws


def attach_will(session_id: int, topic: str, payload: str, qos: int = 1, retain: str = "否") -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒附", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话", "说明": f"会话{session_id}不存在"}
        if sess["state"] != "在线":
            return {"结果": "拒附", "说明": "仅在线会话可附着遗言"}
        dp = _device_policy(conn, sess["device_id"])
        at = now()
        cur = conn.execute(
            "INSERT INTO wills(device_id, session_id, topic, payload, qos, retain, state, ttl_snap, at) VALUES (?,?,?,?,?,?,?,?,?)",
            (sess["device_id"], session_id, topic, payload, qos, retain, "已附着", int(dp["ttl_sec"]), at),
        )
        wid = cur.lastrowid
        conn.execute("UPDATE sessions SET attached_will_id=? WHERE id=?", (wid, session_id))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (
                sess["device_id"],
                "附着",
                f"会话{session_id}->遗言{wid}:{topic};秒快照={dp['ttl_sec']};作用域={dp['shorten_scope']}",
                now(),
            ),
        )
        w = row(conn.execute("SELECT * FROM wills WHERE id=?", (wid,)).fetchone())
        w.update(_will_advance(conn, w))
        return w


def mark_offline(session_id: int, abnormal: bool = True) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒断", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话", "说明": f"会话{session_id}不存在"}
        if sess["state"] != "在线":
            return {"结果": "已离线", "会话": sess}
        reason = "异常断开" if abnormal else "主动卸线"
        conn.execute(
            "UPDATE sessions SET state=?, closed_at=? WHERE id=?",
            ("离线", now(), session_id),
        )
        delivery = None
        advance = None
        if abnormal and pol.get("auto_fire") == "是" and sess.get("attached_will_id"):
            will = row(
                conn.execute("SELECT * FROM wills WHERE id=?", (sess["attached_will_id"],)).fetchone()
            )
            if will and will["state"] == "已附着":
                advance = _will_advance(conn, will)
                cur = conn.execute(
                    "INSERT INTO deliveries(will_id, session_id, device_id, topic, payload, state, reason, at) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        will["id"],
                        session_id,
                        sess["device_id"],
                        will["topic"],
                        will["payload"],
                        "待投",
                        reason,
                        now(),
                    ),
                )
                did = cur.lastrowid
                conn.execute(
                    "UPDATE wills SET state=? WHERE id=?",
                    ("待投", will["id"]),
                )
                delivery = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (did,)).fetchone())
                advance = _will_advance(conn, will)
                delivery["可推进"] = advance["可推进"]
                delivery["可推进旁读"] = advance["可推进旁读"]
                delivery["适用秒"] = advance["适用秒"]
                delivery["尺子"] = advance["尺子"]
        elif not abnormal and sess.get("attached_will_id"):
            conn.execute(
                "UPDATE wills SET state=? WHERE id=?",
                ("卸线作废", sess["attached_will_id"]),
            )
        # 事件读把「落下投递」与「可推进资格」分开记，超龄拒推的笔也能在事件里旁读
        kind = "异常确认" if abnormal else "离线"
        detail = f"会话{session_id}:{reason}"
        if delivery is not None:
            detail += (
                f";投递{delivery['id']};可推进={delivery['可推进']}"
                f";适用秒={delivery['适用秒']};尺子={delivery['尺子']}"
            )
        if abnormal and sess.get("attached_will_id") and delivery is None:
            w = row(conn.execute("SELECT * FROM wills WHERE id=?", (sess["attached_will_id"],)).fetchone())
            if w:
                advance = _will_advance(conn, w)
                detail += f";未落投递;可推进={advance['可推进']};尺子={advance['尺子']}"
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"], kind, detail, now()),
        )
        sess2 = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        out = {"结果": "已离线", "会话": sess2, "投递": delivery, "原因": reason}
        if advance is not None:
            out["可推进"] = advance["可推进"]
            out["可推进旁读"] = advance["可推进旁读"]
            out["适用秒"] = advance["适用秒"]
            out["尺子"] = advance["尺子"]
        return out


def list_deliveries(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            ds = rows(conn.execute("SELECT * FROM deliveries ORDER BY id DESC LIMIT 80").fetchall())
        else:
            ds = rows(
                conn.execute(
                    "SELECT * FROM deliveries WHERE device_id=? ORDER BY id DESC LIMIT 80",
                    (device_id,),
                ).fetchall()
            )
        for d in ds:
            w = conn.execute("SELECT * FROM wills WHERE id=?", (d["will_id"],)).fetchone()
            if w is not None:
                adv = _will_advance(conn, row(w))
                d["可推进"] = adv["可推进"]
                d["可推进旁读"] = adv["可推进旁读"]
                d["适用秒"] = adv["适用秒"]
                d["尺子"] = adv["尺子"]
        return ds


def trial_will_advance(will_id: int) -> dict:
    """遗言级试推进：保存前旧遗言没投递时也能核「若此刻冲出能否成功」，不落收条、不改状态。"""
    with db() as conn:
        w = row(conn.execute("SELECT * FROM wills WHERE id=?", (will_id,)).fetchone())
        if not w:
            return {"结果": "无遗言", "说明": f"遗言{will_id}不存在"}
        adv = _will_advance(conn, w)
        ok = adv["可推进"] == "是"
        return {
            "结果": "试冲可成" if ok else "试冲不可成",
            "说明": "试推进只核资格，不落收条、不改状态；不代替投递廊冲投",
            "遗言": {**w, **adv},
            "可推进": adv["可推进"],
            "可推进旁读": adv["可推进旁读"],
            "适用秒": adv["适用秒"],
            "尺子": adv["尺子"],
        }


def trial_flush_delivery(delivery_id: int) -> dict:
    """试冲：只核「若此刻冲投能否成功」，不落收条、不改状态，供保存前后分格旁读。"""
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒投", "说明": "规钉冻结中"}
        d = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone())
        if not d:
            return {"结果": "无投递", "说明": f"投递{delivery_id}不存在"}
        if d["state"] != "待投":
            return {"结果": "不可试冲", "投递": d}
        w = row(conn.execute("SELECT * FROM wills WHERE id=?", (d["will_id"],)).fetchone())
        adv = _will_advance(conn, w) if w else {"可推进": "是", "可推进旁读": "可推进"}
        ok = adv.get("可推进") == "是"
        d["可推进"] = adv.get("可推进")
        d["可推进旁读"] = adv.get("可推进旁读")
        d["适用秒"] = adv.get("适用秒")
        d["尺子"] = adv.get("尺子")
        return {
            "结果": "试冲可成" if ok else "试冲不可成",
            "说明": "试冲只核资格，不落收条、不改投递状态",
            "投递": d,
            "可推进": adv.get("可推进"),
            "可推进旁读": adv.get("可推进旁读"),
            "适用秒": adv.get("适用秒"),
            "尺子": adv.get("尺子"),
        }


def flush_delivery(delivery_id: int) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒投", "说明": "规钉冻结中"}
        d = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone())
        if not d:
            return {"结果": "无投递", "说明": f"投递{delivery_id}不存在"}
        if d["state"] != "待投":
            return {"结果": "不可投", "投递": d}
        w = row(conn.execute("SELECT * FROM wills WHERE id=?", (d["will_id"],)).fetchone())
        adv = _will_advance(conn, w) if w else {"可推进": "是"}
        if adv.get("可推进") != "是":
            # 改短推进裁决：回溯档下改短后旧遗言按新秒已超龄，冲不出成功收条
            conn.execute(
                "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
                (
                    d["device_id"],
                    "冲投拒",
                    f"投递{delivery_id}:超龄不可推进;适用秒={adv.get('适用秒')};尺子={adv.get('尺子')}",
                    now(),
                ),
            )
            d["可推进"] = adv.get("可推进")
            d["可推进旁读"] = adv.get("可推进旁读")
            d["适用秒"] = adv.get("适用秒")
            d["尺子"] = adv.get("尺子")
            return {"结果": "超龄拒投", "说明": "改短推进作用域下该遗言已超龄，不可冲出成功收条", "投递": d}
        conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("已投", delivery_id))
        conn.execute(
            "UPDATE wills SET state=? WHERE id=?",
            ("已投", d["will_id"]),
        )
        cur = conn.execute(
            "INSERT INTO receipts(delivery_id, code, detail, at) VALUES (?,?,?,?)",
            (delivery_id, "OK", f"主题{d['topic']}", now()),
        )
        rid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (d["device_id"], "投递", f"投递{delivery_id}->收条{rid}", now()),
        )
        return {
            "结果": "已投",
            "投递": row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()),
            "收条": row(conn.execute("SELECT * FROM receipts WHERE id=?", (rid,)).fetchone()),
        }


def void_delivery(delivery_id: int, reason: str = "作废") -> dict:
    with db() as conn:
        d = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone())
        if not d:
            return {"结果": "无投递"}
        if d["state"] not in ("待投", "半投"):
            return {"结果": "不可作废", "投递": d}
        conn.execute(
            "UPDATE deliveries SET state=?, reason=? WHERE id=?",
            ("作废", reason, delivery_id),
        )
        conn.execute("UPDATE wills SET state=? WHERE id=?", ("作废", d["will_id"]))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (d["device_id"], "作废投递", f"投递{delivery_id}:{reason}", now()),
        )
        return {
            "结果": "已作废",
            "投递": row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()),
        }


def list_receipts(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(
                conn.execute(
                    """
                    SELECT r.* FROM receipts r
                    JOIN deliveries d ON d.id = r.delivery_id
                    ORDER BY r.id DESC LIMIT 80
                    """
                ).fetchall()
            )
        return rows(
            conn.execute(
                """
                SELECT r.* FROM receipts r
                JOIN deliveries d ON d.id = r.delivery_id
                WHERE d.device_id=?
                ORDER BY r.id DESC LIMIT 80
                """,
                (device_id,),
            ).fetchall()
        )


def reconnect(session_id: int, new_client_id: str | None = None) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒连", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话"}
        void_flag = pol.get("void_on_reconnect") == "是"
        pending = rows(
            conn.execute(
                "SELECT * FROM deliveries WHERE session_id=? AND state='待投'",
                (session_id,),
            ).fetchall()
        )
        actions = []
        if void_flag:
            for p in pending:
                conn.execute(
                    "UPDATE deliveries SET state=?, reason=? WHERE id=?",
                    ("作废", "重连作废", p["id"]),
                )
                conn.execute("UPDATE wills SET state=? WHERE id=?", ("作废", p["will_id"]))
                actions.append({"投递ID": p["id"], "动作": "作废"})
        else:
            for p in pending:
                actions.append({"投递ID": p["id"], "动作": "仍待投"})
        cid = new_client_id or sess["client_id"]
        cur = conn.execute(
            "INSERT INTO sessions(device_id, client_id, state, attached_will_id, opened_at) VALUES (?,?,?,?,?)",
            (sess["device_id"], cid, "在线", None, now()),
        )
        new_sid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (
                sess["device_id"],
                "重连",
                f"旧{session_id}->新{new_sid};void={void_flag};pending={len(pending)}",
                now(),
            ),
        )
        return {
            "结果": "已重连",
            "旧会话": session_id,
            "新会话": row(conn.execute("SELECT * FROM sessions WHERE id=?", (new_sid,)).fetchone()),
            "规钉作废": "是" if void_flag else "否",
            "待投处置": actions,
        }


def get_policy(device_id: int = 1) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        dp = _device_policy(conn, device_id)
        devs = []
        for d in conn.execute("SELECT id, name FROM devices ORDER BY id").fetchall():
            p = _device_policy(conn, d["id"])
            devs.append(
                {
                    "device_id": d["id"],
                    "name": d["name"],
                    "ttl_sec": p["ttl_sec"],
                    "shorten_scope": p["shorten_scope"],
                    "ttl_changed_at": p["ttl_changed_at"],
                }
            )
        out = dict(pol)
        # 规钉页按端读：存活秒与改短推进作用域取本端那份，别拿全局值顶替
        out["id"] = 1
        out["端ID"] = device_id
        out["ttl_sec"] = dp["ttl_sec"]
        out["shorten_scope"] = dp["shorten_scope"]
        out["ttl_changed_at"] = dp["ttl_changed_at"]
        out["各端"] = devs
        return out


def set_policy(
    device_id: int = 1,
    ttl_sec: int | None = None,
    shorten_scope: str | None = None,
    auto_fire: str | None = None,
    void_on_reconnect: str | None = None,
    freeze: str | None = None,
) -> dict:
    """保存规钉。存活秒/改短推进作用域按端落库，甲改短不动乙。"""
    if shorten_scope is not None and shorten_scope not in SHORTEN_SCOPES:
        return {"结果": "拒拨", "说明": f"改短推进作用域只许两档：{'/'.join(SHORTEN_SCOPES)}"}
    if ttl_sec is not None and int(ttl_sec) <= 0:
        return {"结果": "拒存", "说明": "存活秒须为正整数"}
    globals_ = {
        k: v
        for k, v in {
            "auto_fire": auto_fire,
            "void_on_reconnect": void_on_reconnect,
            "freeze": freeze,
        }.items()
        if v is not None
    }
    with db() as conn:
        before = _device_policy(conn, device_id)
        if ttl_sec is not None or shorten_scope is not None:
            new_ttl = int(ttl_sec) if ttl_sec is not None else int(before["ttl_sec"])
            new_scope = shorten_scope or before["shorten_scope"]
            # 「保存那一拍」：只有真改了秒才推进时间界标，只管此后据此分新旧
            changed_at = now() if (ttl_sec is not None and new_ttl != int(before["ttl_sec"])) else before["ttl_changed_at"]
            conn.execute(
                "UPDATE device_policy SET ttl_sec=?, shorten_scope=?, ttl_changed_at=? WHERE device_id=?",
                (new_ttl, new_scope, changed_at, device_id),
            )
            conn.execute(
                "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
                (
                    device_id,
                    "改短保存",
                    f"端{device_id}:秒{before['ttl_sec']}->{new_ttl};作用域{before['shorten_scope']}->{new_scope};界标={changed_at}",
                    now(),
                ),
            )
        if globals_:
            sets = ", ".join(f"{k}=?" for k in globals_)
            conn.execute(f"UPDATE policy SET {sets} WHERE id=1", tuple(globals_.values()))
            conn.execute(
                "INSERT INTO events(device_id, kind, detail, at) VALUES (1, '规钉', ?, ?)",
                (str(globals_), now()),
            )
    # 提交后再读，免得新连接看不到未落盘的改动
    return get_policy(device_id)



def list_inflight(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM inflight ORDER BY id DESC LIMIT 40").fetchall())
        return rows(
            conn.execute(
                """
                SELECT i.* FROM inflight i
                JOIN sessions s ON s.id = i.session_id
                WHERE s.device_id=?
                ORDER BY i.id DESC LIMIT 40
                """,
                (device_id,),
            ).fetchall()
        )


def half_start(session_id: int, kind: str = "投递") -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒半投", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话"}
        snap = f"ttl={pol['ttl_sec']};auto={pol['auto_fire']};void={pol['void_on_reconnect']}"
        pending = row(
            conn.execute(
                "SELECT * FROM deliveries WHERE session_id=? AND state='待投' ORDER BY id LIMIT 1",
                (session_id,),
            ).fetchone()
        )
        target = f"delivery:{pending['id']}" if pending else f"session:{session_id}"
        if pending:
            conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("半投", pending["id"]))
        cur = conn.execute(
            "INSERT INTO inflight(session_id, kind, target, state, policy_snap, at) VALUES (?,?,?,?,?,?)",
            (session_id, kind, target, "进行中", snap, now()),
        )
        hid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"], "半投起", f"inflight{hid}:{target}", now()),
        )
        return row(conn.execute("SELECT * FROM inflight WHERE id=?", (hid,)).fetchone())


def half_finish(inflight_id: int, success: bool = True) -> dict:
    with db() as conn:
        inf = row(conn.execute("SELECT * FROM inflight WHERE id=?", (inflight_id,)).fetchone())
        if not inf:
            return {"结果": "无半投"}
        if inf["state"] != "进行中":
            return {"结果": "不可收", "半投": inf}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (inf["session_id"],)).fetchone())
        new_state = "完成" if success else "失败回退"
        conn.execute("UPDATE inflight SET state=? WHERE id=?", (new_state, inflight_id))
        if inf["target"].startswith("delivery:"):
            did = int(inf["target"].split(":")[1])
            if success:
                w = row(conn.execute("SELECT * FROM wills WHERE id=?", (d["will_id"],)).fetchone()) if d else None
                adv = _will_advance(conn, w) if w else {"可推进": "是"}
                if adv.get("可推进") != "是":
                    conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("待投", did))
                    conn.execute(
                        "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
                        (
                            sess["device_id"] if sess else 1,
                            "冲投拒",
                            f"半投{inflight_id}:超龄不可推进;适用秒={adv.get('适用秒')};尺子={adv.get('尺子')}",
                            now(),
                        ),
                    )
                    return {
                        "结果": "超龄拒收",
                        "说明": "改短推进作用域下半投目标已超龄，不可冲出成功收条",
                        "半投": row(conn.execute("SELECT * FROM inflight WHERE id=?", (inflight_id,)).fetchone()),
                    }
                conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("已投", did))
                d = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (did,)).fetchone())
                if d:
                    conn.execute("UPDATE wills SET state=? WHERE id=?", ("已投", d["will_id"]))
                    conn.execute(
                        "INSERT INTO receipts(delivery_id, code, detail, at) VALUES (?,?,?,?)",
                        (did, "OK", "半投收口", now()),
                    )
            else:
                conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("待投", did))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"] if sess else 1, "半投收", f"inflight{inflight_id}:{new_state}", now()),
        )
        return {
            "结果": new_state,
            "半投": row(conn.execute("SELECT * FROM inflight WHERE id=?", (inflight_id,)).fetchone()),
        }


def list_events(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT 100").fetchall())
        return rows(
            conn.execute(
                "SELECT * FROM events WHERE device_id=? ORDER BY id DESC LIMIT 100",
                (device_id,),
            ).fetchall()
        )


def get_verify(device_id: int = 1) -> dict:
    with db() as conn:
        proj = rows(
            conn.execute(
                "SELECT * FROM verify_proj WHERE device_id=? ORDER BY id DESC LIMIT 20",
                (device_id,),
            ).fetchall()
        )
        online = conn.execute(
            "SELECT COUNT(*) AS c FROM sessions WHERE device_id=? AND state='在线'",
            (device_id,),
        ).fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) AS c FROM deliveries WHERE device_id=? AND state IN ('待投','半投')",
            (device_id,),
        ).fetchone()["c"]
        receipts = conn.execute(
            """
            SELECT COUNT(*) AS c FROM receipts r
            JOIN deliveries d ON d.id = r.delivery_id
            WHERE d.device_id=?
            """,
            (device_id,),
        ).fetchone()["c"]
        # 可推进笔数：在途里按改短作用域仍可推进的才算；超龄的停在不可推进侧
        advancable = 0
        blocked = 0
        for d in conn.execute(
            "SELECT * FROM deliveries WHERE device_id=? AND state IN ('待投','半投')", (device_id,)
        ).fetchall():
            w = conn.execute("SELECT * FROM wills WHERE id=?", (d["will_id"],)).fetchone()
            if w is not None and _will_advance(conn, row(w))["可推进"] == "是":
                advancable += 1
            else:
                blocked += 1
        dp = _device_policy(conn, device_id)
        measured = (
            f"在线{online}/在途{pending}/可推进{advancable}/不可推进{blocked}/收条{receipts}"
        )
        return {
            "投影列表": proj,
            "实测": measured,
            "在线": online,
            "在途": pending,
            "可推进": advancable,
            "不可推进": blocked,
            "收条数": receipts,
            "存活秒": dp["ttl_sec"],
            "改短推进": dp["shorten_scope"],
        }



def set_verify(device_id: int, kind: str, projection: str) -> dict:
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO verify_proj(device_id, kind, projection, at) VALUES (?,?,?,?)",
            (device_id, kind, projection, now()),
        )
        vid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (device_id, "互证投影", f"{kind}:{projection}", now()),
        )
        return row(conn.execute("SELECT * FROM verify_proj WHERE id=?", (vid,)).fetchone())
