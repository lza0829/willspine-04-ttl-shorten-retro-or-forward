import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

export default function Policy() {
  const [did, setDid] = useState(1);
  const [pol, setPol] = useState(null);
  // 表单值：只有「保存并确认」才落库；未确认离开/取消一律退回已存值
  const [ttl, setTtl] = useState(86400);
  const [scope, setScope] = useState("回溯");
  const [auto, setAuto] = useState("是");
  const [voidR, setVoidR] = useState("否");
  const [freeze, setFreeze] = useState("否");
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [msg, setMsg] = useState("");
  const [saved, setSaved] = useState(null);

  const apply = (p) => {
    setPol(p);
    setTtl(p.ttl_sec);
    setScope(p.shorten_scope || "回溯");
    setAuto(p.auto_fire);
    setVoidR(p.void_on_reconnect);
    setFreeze(p.freeze);
  };

  const load = async () => apply(await api.policy(did));
  useEffect(() => { load().catch(console.error); }, [did]);

  // 秒数/作用域改动标记：保存确认弹层据此提示会重算谁
  const ttlDirty = pol && ttl !== pol.ttl_sec;
  const scopeDirty = pol && scope !== (pol.shorten_scope || "回溯");

  const askSave = () => setConfirmOpen(true);

  const cancelSave = () => {
    setConfirmOpen(false);
    // 关掉确认弹层未确认 → 退回已存秒与作用域，可推进旁读随服务端读数重取
    if (pol) apply(pol);
    setMsg("已取消保存，未确认的秒数与作用域改动已退回已存值");
    load().catch(console.error);
  };

  const confirmSave = async () => {
    const r = await api.setPolicy({
      端ID: did,
      TTL秒: ttl,
      ...(scopeDirty ? { 改短推进: scope } : {}),
      ...(auto !== pol.auto_fire ? { 自动投递: auto } : {}),
      ...(voidR !== pol.void_on_reconnect ? { 重连作废: voidR } : {}),
      ...(freeze !== pol.freeze ? { 冻结: freeze } : {}),
    });    setConfirmOpen(false);
    if (r.结果 === "拒拨" || r.结果 === "拒存") {
      setMsg(formatResult(r));
      return;
    }
    setSaved(r);
    apply(r);
    setMsg(
      formatResult(r) +
        `\n已存秒：${r.ttl_sec}秒 · 改短推进作用域：${r.shorten_scope} · 保存界标：${r.ttl_changed_at}`
    );
  };

  return (
    <div>
      <h1>规钉页</h1>
      <p className="lead">
        存活秒按端保存；改短推进作用域是独立一轴，存活秒输入框、在线失资口径、冻结开关都顶替不了它。
        回溯：保存一落，旧遗言按新秒从附着起点重算，超龄即失去可推进资格；只管此后：旧遗言沿用附着时旧秒，
        只有附着时刻晚于本次保存的遗言才吃新秒。
      </p>
      <div className="row">
        <label>端ID<input type="number" value={did} onChange={(e) => setDid(+e.target.value || 1)} /></label>
        <label>存活秒<input type="number" value={ttl} onChange={(e) => setTtl(+e.target.value || 0)} /></label>
        <label>改短推进作用域
          <select value={scope} onChange={(e) => setScope(e.target.value)}>
            <option value="回溯">回溯（旧遗言也按新秒重算）</option>
            <option value="只管此后">只管此后（旧遗言沿用旧秒）</option>
          </select>
        </label>
        <label>自动投递
          <select value={auto} onChange={(e) => setAuto(e.target.value)}>
            <option value="是">是</option><option value="否">否</option>
          </select>
        </label>
        <label>重连作废
          <select value={voidR} onChange={(e) => setVoidR(e.target.value)}>
            <option value="否">否</option><option value="是">是</option>
          </select>
        </label>
        <label>冻结
          <select value={freeze} onChange={(e) => setFreeze(e.target.value)}>
            <option value="否">否</option><option value="是">是</option>
          </select>
        </label>
        <button onClick={askSave}>保存</button>
        <button className="secondary" onClick={() => { if (pol) apply(pol); load().catch(console.error); }}>
          刷新
        </button>
      </div>

      {pol && (
        <div className="kpi">
          <div className="cell"><div className="n">{pol.ttl_sec}</div><div className="l">存活秒（端{did}）</div></div>
          <div className="cell"><div className="n" style={{ fontSize: 18 }}>{pol.shorten_scope}</div><div className="l">改短推进作用域</div></div>
          <div className="cell"><div className="n" style={{ fontSize: 14 }}>{pol.ttl_changed_at}</div><div className="l">保存界标</div></div>
          <div className="cell"><div className="n">{pol.auto_fire}</div><div className="l">自动投递</div></div>
          <div className="cell"><div className="n">{pol.void_on_reconnect}</div><div className="l">重连作废</div></div>
          <div className="cell"><div className="n">{pol.freeze}</div><div className="l">冻结</div></div>
        </div>
      )}

      {(ttlDirty || scopeDirty) && (
        <div className="panel">
          待保存：存活秒 {pol.ttl_sec} → {ttl}；作用域 {pol.shorten_scope} → {scope}。
          未点「保存」并确认前不落库。
        </div>
      )}

      {pol?.各端?.length > 0 && (
        <div className="panel">
          <strong>各端存活秒与作用域（旁证：甲改短不得动乙）</strong>
          <table>
            <thead><tr><th>端</th><th>名称</th><th>存活秒</th><th>改短推进</th><th>保存界标</th></tr></thead>
            <tbody>
              {pol.各端.map((d) => (
                <tr key={d.device_id}>
                  <td>{d.device_id}</td><td>{d.name}</td><td>{d.ttl_sec}</td>
                  <td>{d.shorten_scope}</td><td>{d.ttl_changed_at}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {confirmOpen && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" onClick={cancelSave}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h2>确认保存存活秒与改短推进？</h2>
            <p>
              端{did}：存活秒 <b>{pol?.ttl_sec}</b> → <b>{ttl}</b>；改短推进作用域
              <b> {pol?.shorten_scope}</b> → <b>{scope}</b>。
            </p>
            <p className="muted">
              回溯：保存一落，旧遗言按新秒从附着起点重算，超龄立刻失去可推进资格。
              只管此后：旧遗言沿用附着时旧秒，仅此后新附着吃新秒。
            </p>
            <div className="row">
              <button onClick={confirmSave}>确认保存</button>
              <button className="secondary" onClick={cancelSave}>取消（退回已存值）</button>
            </div>
          </div>
        </div>
      )}

      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
