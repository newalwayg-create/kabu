/* 相場サイクル・注目業種・33業種の資金フロー。cycle.json（python -m kabu_cycle が作る）を描く。
   アプリの「今日」と cycle.html の両方で使う。根拠は research/cycle/README.md。 */
"use strict";
(function () {
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const sg = (v, d = 2) => v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(d) + "%";
  const col = v => v > 0 ? "var(--red)" : v < 0 ? "var(--green)" : "var(--sub)";  // 日本式: 上げ=赤、下げ=緑
  const AMBER = "#e8b33a";
  const PER = { d: "日", w: "週", m: "月" };
  const PER_LONG = { d: "今日（前日比）", w: "1週間", m: "1ヶ月" };
  const TO_BASE = { d: "過去20日平均", w: "過去3ヶ月平均", m: "過去6ヶ月平均" };
  const st = { per: "w", open: new Set(), D: null, el: null };

  // ---------- 時計 ----------
  function clock(d) {
    const S = 300, c = S / 2, R = 128;
    const P = Object.fromEntries(d.phases.map(p => [p.key, p]));
    const X = v => c + v * R, Y = v => c - v * R;
    // 金融=左上、業績=右上、逆金融=右下、逆業績=左下（軸は「変化の向き」）
    const quad = (k, a0) => {
      const a1 = a0 + Math.PI / 2;
      return `<path d="M${c},${c} L${c + R * Math.cos(a0)},${c - R * Math.sin(a0)} A${R},${R} 0 0,0 ${c + R * Math.cos(a1)},${c - R * Math.sin(a1)} Z"
        fill="${P[k].color}" fill-opacity="${d.now.phase === k ? 0.30 : 0.10}"/>`;
    };
    // 33業種の位置（直近3年の感応度）。点の大きさ＝今週の相対の強さ
    const dots = d.sectors.map(s => {
      const e = s.flow.w.ex ?? 0, rr = Math.min(6, 1.8 + Math.abs(e) * 0.9);
      return `<circle cx="${X(s.x * 0.92)}" cy="${Y(s.y * 0.92)}" r="${rr.toFixed(1)}" fill="${e >= 0 ? "var(--red)" : "var(--green)"}" fill-opacity=".35"><title>${esc(s.name)} 週 ${sg(s.flow.w.ex)}</title></circle>`;
    }).join("");
    const tr = d.trail, n = tr.length;
    let trail = "";
    for (let i = 1; i < n; i++) {
      const o = 0.15 + 0.75 * i / n;
      trail += `<line x1="${X(tr[i - 1].x)}" y1="${Y(tr[i - 1].y)}" x2="${X(tr[i].x)}" y2="${Y(tr[i].y)}" stroke="var(--text)" stroke-opacity="${o.toFixed(2)}" stroke-width="2" stroke-linecap="round"/>`;
    }
    const tm = d.today_moves || [];
    const today = tm.length ? `<polyline points="${[d.prev, ...tm].map(p => `${X(p.x)},${Y(p.y)}`).join(" ")}" fill="none" stroke="${AMBER}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>` : "";
    const lab = (t, x, y) => `<text x="${x}" y="${y}" text-anchor="middle" font-size="17" font-weight="700" fill="var(--text)">${t}</text>`;
    const axis = (t, x, y, a) => `<text x="${x}" y="${y}" text-anchor="${a}" font-size="12" fill="var(--sub)">${t}</text>`;
    return `<svg viewBox="-12 -4 ${S + 24} ${S + 8}" class="cy-clock" role="img" aria-label="相場サイクル時計">
      ${quad("gyoseki", 0)}${quad("kinyu", Math.PI / 2)}${quad("gyaku_gyoseki", Math.PI)}${quad("gyaku_kinyu", 1.5 * Math.PI)}
      <circle cx="${c}" cy="${c}" r="${R}" fill="none" stroke="var(--line)"/>
      <line x1="${c - R}" x2="${c + R}" y1="${c}" y2="${c}" stroke="var(--line)"/><line y1="${c - R}" y2="${c + R}" x1="${c}" x2="${c}" stroke="var(--line)"/>
      ${dots}
      ${axis("景気敏感↑", c, c - R + 15, "middle")}${axis("ディフェンシブ↓", c, c + R - 7, "middle")}
      ${axis("←金利低下", c - R + 5, c - 5, "start")}${axis("金利上昇→", c + R - 5, c - 5, "end")}
      ${lab(P.kinyu.label, c - R * 0.86, c - R * 0.86)}${lab(P.gyoseki.label, c + R * 0.86, c - R * 0.86)}
      ${lab(P.gyaku_gyoseki.label, c - R * 0.86, c + R * 0.98)}${lab(P.gyaku_kinyu.label, c + R * 0.86, c + R * 0.98)}
      ${trail}
      ${n ? `<circle cx="${X(tr[0].x)}" cy="${Y(tr[0].y)}" r="4" fill="var(--card)" stroke="var(--text)" stroke-opacity=".5" stroke-width="1.5"/>` : ""}
      ${today}
      <circle cx="${X(d.now.x)}" cy="${Y(d.now.y)}" r="8" fill="${P[d.now.phase].color}" stroke="var(--text)" stroke-width="2.5"/>
    </svg>`;
  }

  // 今日の動き（拡大）: 前日の位置と今日の軌跡が全部入る範囲を、縦横同じ縮尺で
  function zoom(d) {
    const tm = d.today_moves || [];
    const W = 150, H = 130, pad = 14;
    if (!tm.length) return `<div class="cy-zoom-empty">場が開くと<br>今日の動きが出ます</div>`;
    const dx = tm.map(p => p.x - d.prev.x), dy = tm.map(p => p.y - d.prev.y);
    const xs = [0, ...dx], ys = [0, ...dy];
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    const m = Math.max(0.005, (Math.max(...xs) - Math.min(...xs)) / 2, (Math.max(...ys) - Math.min(...ys)) / 2) * 1.2;
    const X = v => W / 2 + (v - cx) / m * (W / 2 - pad), Y = v => H / 2 - (v - cy) / m * (H / 2 - pad);
    const pts = [[0, 0], ...dx.map((v, i) => [v, dy[i]])];
    const marks = tm.map((p, i) => ({ p, i })).filter(({ p, i }) => i === 0 || i === tm.length - 1 || p.t.endsWith(":00"));
    return `<svg viewBox="0 -12 ${W} ${H + 12}" class="cy-zoom" role="img" aria-label="今日の動き">
      <rect x=".5" y=".5" width="${W - 1}" height="${H - 1}" fill="none" stroke="var(--line)"/>
      <line x1="${X(0)}" x2="${X(0)}" y1="0" y2="${H}" stroke="var(--sub)" stroke-dasharray="3 3" stroke-opacity=".6"/>
      <line y1="${Y(0)}" y2="${Y(0)}" x1="0" x2="${W}" stroke="var(--sub)" stroke-dasharray="3 3" stroke-opacity=".6"/>
      <text x="${W / 2}" y="-3" text-anchor="middle" font-size="9" fill="var(--sub)">景気敏感↑</text>
      <polyline points="${pts.map(([a, b]) => `${X(a).toFixed(1)},${Y(b).toFixed(1)}`).join(" ")}" fill="none" stroke="${AMBER}" stroke-width="2" stroke-linejoin="round"/>
      <circle cx="${X(0)}" cy="${Y(0)}" r="3.5" fill="var(--card)" stroke="var(--sub)" stroke-width="1.5"/>
      ${marks.map(({ p, i }) => `<circle cx="${X(dx[i])}" cy="${Y(dy[i])}" r="${i === tm.length - 1 ? 4 : 2}" fill="${AMBER}"/>` +
        (i === 0 || i === tm.length - 1 ? `<text x="${X(dx[i]) + (X(dx[i]) > W - 34 ? -5 : 5)}" y="${Y(dy[i]) + (i ? 12 : -4)}" text-anchor="${X(dx[i]) > W - 34 ? "end" : "start"}" font-size="9" font-weight="700" fill="${AMBER}">${p.t}</text>` : "")).join("")}
    </svg>
    <div class="cy-axis">金利上昇→</div>`;
  }

  function cycleCard(d) {
    const P = Object.fromEntries(d.phases.map(p => [p.key, p]));
    const now = P[d.now.phase], best = P[d.best_today];
    const head = `業種の動きは<b>${esc(now.label)}相場型</b>（${esc(now.desc)}）。` +
      `${d.intraday ? "今日はここまで" : "前日は"}<b>${esc(best.label)}型</b>の業種が最も強い（${sg(best.today)}）。` +
      `<span class="muted">TOPIX 今日 ${sg(d.topix.d)}・1ヶ月 ${sg(d.topix.m)}</span>`;
    const rows = d.phases.map(p => `<tr class="${p.key === d.now.phase ? "on" : ""}"><td><i style="background:${p.color}"></i>${esc(p.label)}<div class="cy-mem">${esc(p.sectors.join("・"))}</div></td>
      ${["today", "w1", "m1"].map(k => `<td class="r" style="color:${col(p[k])}">${sg(p[k])}</td>`).join("")}</tr>`).join("");
    return `<div class="card cy">
      <div class="row"><b class="cy-title">相場サイクル</b><span class="muted">日本・TOPIX比 ・ ${esc(d.asof)}</span></div>
      <p class="cy-head">${head}</p>
      <div class="cy-figs"><div class="cy-left">${clock(d)}</div>
        <div class="cy-right">${zoom(d)}<div class="muted cy-cap">今日の動き（拡大）<br>白丸・点線＝前日終値のままの位置</div></div></div>
      <table class="cy-tbl"><tr><th>型（いまの業種）</th><th class="r">今日</th><th class="r">1週</th><th class="r">1ヶ月</th></tr>${rows}</table>
      <details class="muted cy-note"><summary>見かた・根拠</summary>
        <p>33業種を、直近3年の値動きから「景気敏感か（TOPIXへのβ）」「金利上昇に強いか（国内債券ETFが下がる週の強さ）」で置き（薄い点、大きさ＝今週の強さ）、
        直近${d.window}営業日の対TOPIX騰落で重み付けした向きが針です。白い線は過去40日（薄い方が古い）。上げ=赤、下げ=緑。</p>
        <p>・浦上『相場の四季』の金融相場は「不況下の株高」。軸は景気や金利の水準ではなく、市場が織り込む向きです。<br>
        ・業種の金利への反応は時期で変わる（2023年以降は金利上昇＝円高で輸出株が弱い）ので、型に入る業種は毎回測り直しています。<br>
        ・${esc(d.evidence.clockwise)}。<br>
        ・米国の研究では、景気の転換点を完璧に当てても業種ローテーションの超過は年2%程度で、判定の遅れとコストで消える（Stangl ほか 2009）。売買の合図ではありません。</p>
      </details>
    </div>`;
  }

  // ---------- 注目業種（12-1ヶ月モメンタム上位） ----------
  function stocksTable(s) {
    return `<table class="cy-stk"><tr><th>代表銘柄</th><th class="r">株価</th><th class="r">日</th><th class="r">週</th><th class="r">月</th></tr>
      ${s.stocks.map(k => `<tr><td>${esc(k.name)}<span class="code">${k.code}</span></td><td class="r">${k.close == null ? "—" : k.close.toLocaleString("ja-JP")}</td>
        ${["d", "w", "m"].map(p => `<td class="r" style="color:${col(k[p])}">${sg(k[p], 1)}</td>`).join("")}</tr>`).join("")}
    </table><div class="muted">騰落はTOPIX比。代表銘柄は業種の時価総額上位から2〜6銘柄。</div>`;
  }

  function picksCard(d) {
    const by = Object.fromEntries(d.sectors.map(s => [s.name, s]));
    const P = Object.fromEntries(d.phases.map(p => [p.key, p]));
    const items = d.picks.map((n, i) => {
      const s = by[n], f = s.flow.w, key = "p:" + n;
      return `<div class="cy-pick tap" data-cys="${esc(key)}">
        <div class="row"><div><b class="cy-rank">${i + 1}</b><b>${esc(n)}</b> <span class="chip" style="background:${P[s.phase].color}33">${esc(P[s.phase].label)}型</span></div>
          <div class="r"><b style="color:${col(s.mom)}">${sg(s.mom, 1)}</b><div class="muted">12-1ヶ月</div></div></div>
        <div class="muted">今週 ${sg(f.ex)}${f.state ? `・<span style="color:${f.state.startsWith("流入") ? "var(--red)" : "var(--green)"}">${esc(f.state)}</span>` : ""} ・ 今月 ${sg(s.flow.m.ex)}</div>
        ${st.open.has(key) ? stocksTable(s) : ""}
      </div>`;
    }).join("");
    return `<div class="card cy">
      <div class="row"><b class="cy-title">注目業種</b><span class="muted">12-1ヶ月モメンタム上位5</span></div>
      ${items}
      <p class="muted">業種をタップすると代表銘柄。${esc(d.evidence.momentum)}。代表銘柄は今の大型株なので水準は割り引いて見る。推奨・売買の合図ではありません。</p>
    </div>`;
  }

  // ---------- 33業種の資金流出入（日・週・月） ----------
  function flowCard(d) {
    const p = st.per;
    const rows = [...d.sectors].sort((a, b) => (b.flow[p].ex ?? -99) - (a.flow[p].ex ?? -99));
    const mx = Math.max(0.5, ...rows.map(s => Math.abs(s.flow[p].ex ?? 0)));
    const P = Object.fromEntries(d.phases.map(q => [q.key, q]));
    const nin = rows.filter(s => s.flow[p].state.startsWith("流入")).length, nout = rows.filter(s => s.flow[p].state.startsWith("流出")).length;
    const body = rows.map(s => {
      const f = s.flow[p], w = Math.abs(f.ex ?? 0) / mx * 50, key = "f:" + s.name;
      const chip = f.state ? `<span class="chip ${f.state.startsWith("流入") ? "sell" : "buy"}">${f.state.startsWith("流入") ? "流入" : "流出"}${f.state.includes("代金増") ? "＋代金" : ""}</span>` : "";
      return `<tr class="tap" data-cys="${esc(key)}"><td><i style="background:${P[s.phase].color}"></i>${esc(s.name)}</td>
        <td class="cy-bar"><span style="${(f.ex ?? 0) >= 0 ? `left:50%;width:${w}%;background:var(--red)` : `right:50%;width:${w}%;background:var(--green)`}"></span></td>
        <td class="r" style="color:${col(f.ex)}">${sg(f.ex)}</td><td class="r muted">×${f.vol == null ? "—" : f.vol.toFixed(2)}</td><td class="r">${chip}</td></tr>
        ${st.open.has(key) ? `<tr><td colspan="5">${stocksTable(s)}<div class="muted">景気感応度 β${s.beta_m} ・ 金利感応度 ${s.beta_r > 0 ? "+" : ""}${s.beta_r} ・ 12-1ヶ月 ${sg(s.mom, 1)}（${s.mom_rank}位）</div></td></tr>` : ""}`;
    }).join("");
    return `<div class="card cy">
      <div class="row"><b class="cy-title">33業種の資金流出入</b><span class="muted">流入${nin}・流出${nout}</span></div>
      <div class="seg cy-seg">${Object.entries(PER).map(([k, v]) => `<button data-cyp="${k}" class="${k === p ? "on" : ""}">${v}</button>`).join("")}</div>
      <table class="cy-flow"><tr><th>業種</th><th></th><th class="r">TOPIX比</th><th class="r">代金</th><th class="r">判定</th></tr>${body}</table>
      <p class="muted">${PER_LONG[p]}の対TOPIX騰落。代金＝売買代金が${TO_BASE[p]}の何倍か${d.intraday && p === "d" ? "（場中は今の時刻までを1日分に引き延ばした推定）" : ""}。
      流入／流出＝騰落がその業種のふだんの振れ幅の${d.params.z_flow}倍以上、＋代金＝売買代金も${d.params.vol_up}倍以上。
      株価と売買代金からの推定で、実際の資金の出入りを数えたものではありません。${esc(d.evidence.flow)}。色の点は型。行をタップすると代表銘柄。</p>
    </div>`;
  }

  window.renderCycle = function (d) {
    return cycleCard(d) + picksCard(d) + flowCard(d);
  };

  function draw() { if (st.el && st.D) st.el.innerHTML = window.renderCycle(st.D); }

  window.loadCycle = async function (el, url = "cycle.json") {
    st.el = el;
    if (!el.dataset.cyBound) {
      el.dataset.cyBound = "1";
      el.addEventListener("click", e => {
        const p = e.target.closest("[data-cyp]"), s = e.target.closest("[data-cys]");
        if (p) { st.per = p.dataset.cyp; draw(); }
        else if (s) { const k = s.dataset.cys; st.open.has(k) ? st.open.delete(k) : st.open.add(k); draw(); }
      });
    }
    if (st.D) draw();  // タブを戻ったときはすぐ前のデータを出す
    try {
      const r = await fetch(url + "?t=" + Date.now(), { cache: "no-store" });
      if (!r.ok) throw new Error(r.status);
      st.D = await r.json();
      draw();
    } catch (e) { if (!st.D) el.innerHTML = ""; }
  };
})();
