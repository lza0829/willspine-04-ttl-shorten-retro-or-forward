import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

export default function Offline() {
  const [sid, setSid] = useState(1);
  const [did, setDid] = useState(1);
  const [abn, setAbn] = useState("是");
  const [pol, setPol] = useState(null);
  const [msg, setMsg] = useState("");
  const [last, setLast] = useState(null);
  useEffect(() => {
    api.policy(did).then((p) => setPol(p)).catch(console.error);
  }, [did]);
  const go = async () => {
    const r = await api.offline({ 会话ID: sid, 异常: abn === "是" });
    setLast(r);
    setMsg(formatResult(r));
  };
  return (
    <div>
      <h1>离线槌</h1>
      <p className="lead">
        标记会话离线。异常断开且规钉允许自动投递时，会把附着遗言推进投递廊；能否冲出成功收条由本端
        改短推进作用域与存活秒裁决。主动卸线不推进，本单试验里不要点。
      </p>
      <div className="panel" style={{ marginBottom: 12 }}>
        规钉旁读 · 端{did} 存活秒：<b>{pol?.ttl_sec ?? "-"}</b> · 改短推进作用域：<b>{pol?.shorten_scope ?? "-"}</b>
        · 保存界标：{pol?.ttl_changed_at ?? "-"}（改作用域在规钉页，旁读顶替不了拨位）
      </div>
      <div className="row">
        <label>端ID（旁读用）<input type="number" value={did} onChange={(e) => setDid(+e.target.value || 1)} /></label>
        <label>会话ID<input type="number" value={sid} onChange={(e) => setSid(+e.target.value || 1)} /></label>
        <label>异常断开
          <select value={abn} onChange={(e) => setAbn(e.target.value)}>
            <option value="是">是</option>
            <option value="否">否（主动卸线）</option>
          </select>
        </label>
        <button onClick={go}>打离线</button>
      </div>
      {last?.投递 && (
        <div className="panel">
          刚落投递：{last.投递.topic} · 可推进 <b>{last.投递.可推进旁读}</b> · 适用秒 {last.投递.适用秒} · 尺子 {last.投递.尺子}
          （旁读不等于冲投，冲投请到投递廊）
        </div>
      )}
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
