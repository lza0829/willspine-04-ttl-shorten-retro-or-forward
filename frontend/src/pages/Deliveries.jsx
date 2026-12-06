import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { formatResult } from "../format";

export default function Deliveries() {
  const [params] = useSearchParams();
  const [did, setDid] = useState(+(params.get("端ID") || 1));
  const [list, setList] = useState([]);
  const [tid, setTid] = useState(1);
  const [pol, setPol] = useState(null);
  const [msg, setMsg] = useState("");
  const load = async () => {
    const [d, p] = await Promise.all([api.deliveries(did), api.policy(did)]);
    setList(d.列表 || []);
    setPol(p);
  };
  useEffect(() => { load().catch(console.error); }, [did]);
  const flush = async () => {
    setMsg(formatResult(await api.flush({ 投递ID: tid })));
    await load();
  };
  const trial = async () => {
    setMsg(formatResult(await api.trialFlush({ 投递ID: tid })));
    await load();
  };
  const voidD = async () => {
    setMsg(formatResult(await api.voidD({ 投递ID: tid, 原因: "人工作废" })));
    await load();
  };
  return (
    <div>
      <h1>投递廊</h1>
      <p className="lead">
        异常断开触发的遗言投递队列。可冲成已投，也可作废。改短推进裁决在这里生效：回溯档下旧遗言按本端新秒
        从附着起点重算，超龄即冲不出成功收条。
      </p>
      <div className="panel" style={{ marginBottom: 12 }}>
        规钉旁读 · 端{did} 存活秒：<b>{pol?.ttl_sec ?? "-"}</b> · 改短推进作用域：<b>{pol?.shorten_scope ?? "-"}</b>
        （旁读只展示当前档，拨位在<Link to="/policy">规钉页</Link>）
      </div>
      <div className="row">
        <label>端ID<input type="number" value={did} onChange={(e) => setDid(+e.target.value || 1)} /></label>
        <label>投递ID<input type="number" value={tid} onChange={(e) => setTid(+e.target.value || 1)} /></label>
        <button onClick={flush}>冲投</button>
        <button className="secondary" onClick={trial}>试冲（只核不落收条）</button>
        <button className="secondary" onClick={voidD}>作废</button>
        <button className="secondary" onClick={load}>刷新</button>
        <Link to={`/wills?端ID=${did}`}>回遗言格</Link>
      </div>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>ID</th><th>遗言</th><th>会话</th><th>主题</th><th>状态</th>
              <th>可推进</th><th>适用秒</th><th>尺子</th><th>原因</th><th>时间</th>
            </tr>
          </thead>
          <tbody>
            {list.map((d) => (
              <tr key={d.id}>
                <td>{d.id}</td><td>{d.will_id}</td><td>{d.session_id}</td>
                <td>{d.topic}</td><td>{d.state}</td>
                <td><span className={`pill ${d.可推进 === "是" ? "ok" : "bad"}`}>{d.可推进旁读 || "-"}</span></td>
                <td>{d.适用秒 ?? "-"}</td><td>{d.尺子 ?? "-"}</td>
                <td>{d.reason}</td><td>{d.at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
