import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

export default function Verify() {
  const [did, setDid] = useState(1);
  const [data, setData] = useState(null);
  const [kind, setKind] = useState("会话册");
  const [proj, setProj] = useState("甲在线且旧遗言可推进");
  const [msg, setMsg] = useState("");
  const load = async () => setData(await api.verify(did));
  useEffect(() => { load().catch(console.error); }, [did]);
  const save = async () => {
    setMsg(formatResult(await api.setVerify({ 端ID: did, 种类: kind, 投影: proj })));
    await load();
  };
  return (
    <div>
      <h1>互证屏</h1>
      <p className="lead">
          会话册投影与收条实测对照。实测按在线/在途/可推进/不可推进/收条当场算；改短推进作用域与存活秒也随端读出，
          回溯档下超龄的旧遗言停在「不可推进」侧，不会计入可推进。
      </p>
      <div className="row">
        <label>端ID<input type="number" value={did} onChange={(e) => setDid(+e.target.value || 1)} /></label>
        <label>种类<input value={kind} onChange={(e) => setKind(e.target.value)} /></label>
        <label>投影<input value={proj} onChange={(e) => setProj(e.target.value)} style={{ minWidth: 260 }} /></label>
        <button onClick={save}>写投影</button>
        <button className="secondary" onClick={load}>刷新</button>
      </div>
      {data && (
        <div className="kpi">
          <div className="cell"><div className="n">{data.在线}</div><div className="l">在线</div></div>
          <div className="cell"><div className="n">{data.在途}</div><div className="l">在途</div></div>
          <div className="cell"><div className="n">{data.可推进}</div><div className="l">可推进</div></div>
          <div className="cell"><div className="n">{data.不可推进}</div><div className="l">不可推进(超龄)</div></div>
          <div className="cell"><div className="n">{data.收条数}</div><div className="l">收条数</div></div>
          <div className="cell"><div className="n">{data.存活秒}</div><div className="l">存活秒</div></div>
          <div className="cell"><div className="n" style={{ fontSize: 16 }}>{data.改短推进}</div><div className="l">改短推进作用域</div></div>
          <div className="cell"><div className="n" style={{ fontSize: 14 }}>{data.实测}</div><div className="l">实测串</div></div>
        </div>
      )}
      <div className="panel">
        <table>
          <thead><tr><th>ID</th><th>种类</th><th>投影</th><th>时间</th></tr></thead>
          <tbody>
            {(data?.投影列表 || []).map((p) => (
              <tr key={p.id}>
                <td>{p.id}</td><td>{p.kind}</td><td>{p.projection}</td><td>{p.at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
