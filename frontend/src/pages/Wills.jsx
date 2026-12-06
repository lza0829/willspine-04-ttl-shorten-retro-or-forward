import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { formatResult } from "../format";

export default function Wills() {
  const [params] = useSearchParams();
  const initial = +(params.get("端ID") || 1);
  const [did, setDid] = useState(initial);
  const [list, setList] = useState([]);
  const [tid, setTid] = useState(1);
  const [msg, setMsg] = useState("");
  const load = async () => setList((await api.wills(did)).列表 || []);
  useEffect(() => { load().catch(console.error); }, [did]);
  const trial = async () => {
    // 试推进只核资格、不落收条：保存前的「能否冲成功」单记一格，不代替投递廊冲投
    setMsg(formatResult(await api.trialWill({ 遗言ID: tid })));
    await load();
  };
  return (
    <div>
      <h1>遗言格</h1>
      <p className="lead">
        遗言主题、载荷、状态与「可推进旁读」。可推进按本端改短推进作用域与存活秒当场算，从附着起点重算；
        这一格不能代替投递廊冲投。
      </p>
      <div className="row">
        <label>端ID<input type="number" value={did} onChange={(e) => setDid(+e.target.value || 1)} /></label>
        <label>遗言ID<input type="number" value={tid} onChange={(e) => setTid(+e.target.value || 1)} /></label>
        <button onClick={trial}>试推进（只核不冲）</button>
        <button className="secondary" onClick={load}>刷新</button>
        <Link to="/policy">去规钉页拨作用域</Link>
        <Link to="/deliveries" state={{ did }}>去投递廊冲投</Link>
      </div>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>ID</th><th>会话</th><th>主题</th><th>载荷</th><th>状态</th>
              <th>可推进</th><th>适用秒</th><th>尺子</th><th>附着秒龄</th><th>附着时刻</th><th>已存秒</th>
            </tr>
          </thead>
          <tbody>
            {list.map((w) => (
              <tr key={w.id}>
                <td>{w.id}</td><td>{w.session_id}</td><td>{w.topic}</td><td>{w.payload}</td>
                <td>{w.state}</td>
                <td>
                  <span className={`pill ${w.可推进 === "是" ? "ok" : "bad"}`}>{w.可推进旁读}</span>
                </td>
                <td>{w.适用秒}</td><td>{w.尺子}</td><td>{w.附着秒龄}</td>
                <td>{w.附着时刻}</td><td>{w.已存秒}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
