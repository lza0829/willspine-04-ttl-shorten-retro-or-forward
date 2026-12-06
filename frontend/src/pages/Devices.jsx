import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

export default function Devices() {
  const [list, setList] = useState([]);
  const [pols, setPols] = useState({});
  const load = async () => {
    const r = await api.devices();
    setList(r.列表 || []);
    const ps = {};
    await Promise.all((r.列表 || []).map(async (d) => { ps[d.id] = await api.policy(d.id); }));
    setPols(ps);
  };
  useEffect(() => { load().catch(console.error); }, []);
  return (
    <div>
      <h1>端签页</h1>
      <p className="lead">
        边端登记。会话、遗言、投递都挂在端下面；每端的存活秒与改短推进作用域也在这里旁读，
        可从某端直接去看它的遗言格与规钉页。
      </p>
      <div className="row">
        <button className="secondary" onClick={load}>刷新</button>
      </div>
      <div className="panel">
        <table>
          <thead>
            <tr><th>ID</th><th>名称</th><th>站点</th><th>启用</th><th>存活秒</th><th>改短推进</th><th>看</th></tr>
          </thead>
          <tbody>
            {list.map((d) => (
              <tr key={d.id}>
                <td>{d.id}</td><td>{d.name}</td><td>{d.site}</td><td>{d.active}</td>
                <td>{pols[d.id]?.ttl_sec ?? "-"}</td>
                <td>{pols[d.id]?.shorten_scope ?? "-"}</td>
                <td>
                  <Link to={`/wills?端ID=${d.id}`}>遗言格</Link> · <Link to={`/deliveries?端ID=${d.id}`}>投递廊</Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
