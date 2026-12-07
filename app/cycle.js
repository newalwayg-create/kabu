/* 相場サイクル時計。cycle.json（python -m kabu_cycle が作る）を描く。アプリの「今日」と cycle.html の両方で使う。 */
"use strict";
(function () {
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const sg = v => (v > 0 ? "+" : "") + v.toFixed(2) + "%";
  const col = v => v > 0 ? "var(--red)" : v < 0 ? "var(--green)" : "var(--sub)";  // 日本式: 上げ=赤、下げ=緑
  const AMBER = "#e8b33a";

  function clock(d) {
    const S = 300, c = S / 2, R = 128;
    const P = Object.fromEntries(d.phases.map(p => [p.key, p]));
    const X = v => c + v * R, Y = v => c - v * R;
    // 象限: 金融=左上、業績=右上、逆金融=右下、逆業績=左下
    const quad = (k, a0) => {
      const a1 = a0 + Math.PI / 2;
      return `<path d="M${c},${c} L${c + R * Math.cos(a0)},${c - R * Math.sin(a0)} A${R},${R} 0 0,0 ${c + R * Math.cos(a1)},${c - R * Math.sin(a1)} Z"
        fill="${P[k].color}" fill-opacity="${d.now.phase === k ? 0.30 : 0.10}"/>`;
    };
    const tr = d.trail, n = tr.length;
    let trail = "";
    for (let i = 1; i < n; i++) {
      const o = 0.15 + 0.75 * i / n;
      trail += `<line x1="${X(tr[i - 1].x)}" y1="${Y(tr[i - 1].y)}" x2="${X(tr[i].x)}" y2="${Y(tr[i].y)}" stroke="var(--text)" stroke-opacity="${o.toFixed(2)}" stroke-width="2" stroke-linecap="round"/>`;
    }
    const tm = d.today_moves || [];
    const today = tm.length ? `<polyline points="${[d.prev, ...tm].map(p => `${X(p.x)},${Y(p.y)}`).join(" ")}" fill="none" stroke="${AMBER}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>` : "";
    const lab = (t, x, y, a = "middle", w = 700, sz = 17) => `<text x="${x}" y="${y}" text-anchor="${a}" font-size="${sz}" font-weight="${w}" fill="var(--text)">${t}</text>`;
    const axis = (t, x, y, a) => `<text x="${x}" y="${y}" text-anchor="${a}" font-size="13" fill="var(--sub)">${t}</text>`;
    return `<svg viewBox="-12 -4 ${S + 24} ${S + 8}" class="cy-clock" role="img" aria-label="相場サイクル時計">
      ${quad("gyoseki", 0)}${quad("kinyu", Math.PI / 2)}${quad("gyaku_gyoseki", Math.PI)}${quad("gyaku_kinyu", 1.5 * Math.PI)}
      <circle cx="${c}" cy="${c}" r="${R}" fill="none" stroke="var(--line)"/>
      <line x1="${c - R}" x2="${c + R}" y1="${c}" y2="${c}" stroke="var(--line)"/><line y1="${c - R}" y2="${c + R}" x1="${c}" x2="${c}" stroke="var(--line)"/>
      ${axis("景気 強い", c, c - R + 16, "middle")}${axis("景気 悪い", c, c + R - 8, "middle")}
      ${axis("金利低い", c - R + 6, c - 5, "start")}${axis("金利高い", c + R - 6, c - 5, "end")}
      ${lab(P.kinyu.label, c - R * 0.86, c - R * 0.86, "middle")}${lab(P.gyoseki.label, c + R * 0.86, c - R * 0.86, "middle")}
      ${lab(P.gyaku_gyoseki.label, c - R * 0.86, c + R * 0.98, "middle")}${lab(P.gyaku_kinyu.label, c + R * 0.86, c + R * 0.98, "middle")}
      ${trail}
      ${n ? `<circle cx="${X(tr[0].x)}" cy="${Y(tr[0].y)}" r="4" fill="var(--card)" stroke="var(--text)" stroke-opacity=".5" stroke-width="1.5"/>` : ""}
      ${today}
      <circle cx="${X(d.now.x)}" cy="${Y(d.now.y)}" r="8" fill="${P[d.now.phase].color}" stroke="var(--text)" stroke-width="2.5"/>
    </svg>`;
  }

  // 今日の動き（拡大）: 前日の位置を中心に、今日の軌跡だけを大きく描く
  function zoom(d) {
    const tm = d.today_moves || [];
    const W = 150, H = 130, pad = 14;
    if (!tm.length) return `<div class="cy-zoom-empty">場が開くと<br>今日の動きが出ます</div>`;
    const dx = tm.map(p => p.x - d.prev.x), dy = tm.map(p => p.y - d.prev.y);
    // 前日の位置と今日の軌跡が全部入る範囲（縦横同じ縮尺）
    const xs = [0, ...dx], ys = [0, ...dy];
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    const m = Math.max(0.005, (Math.max(...xs) - Math.min(...xs)) / 2, (Math.max(...ys) - Math.min(...ys)) / 2) * 1.2;
    const X = v => W / 2 + (v - cx) / m * (W / 2 - pad), Y = v => H / 2 - (v - cy) / m * (H / 2 - pad);
    const pts = [[0, 0], ...dx.map((v, i) => [v, dy[i]])];
    // 時刻のラベル: 寄り付き・毎時ちょうど・最新
    const marks = tm.map((p, i) => ({ p, i })).filter(({ p, i }) => i === 0 || i === tm.length - 1 || p.t.endsWith(":00"));
    return `<svg viewBox="0 -12 ${W} ${H + 12}" class="cy-zoom" role="img" aria-label="今日の動き">
      <rect x=".5" y=".5" width="${W - 1}" height="${H - 1}" fill="none" stroke="var(--line)"/>
      <line x1="${X(0)}" x2="${X(0)}" y1="0" y2="${H}" stroke="var(--sub)" stroke-dasharray="3 3" stroke-opacity=".6"/>
      <line y1="${Y(0)}" y2="${Y(0)}" x1="0" x2="${W}" stroke="var(--sub)" stroke-dasharray="3 3" stroke-opacity=".6"/>
      <text x="${W / 2}" y="-3" text-anchor="middle" font-size="9" fill="var(--sub)">景気↑</text>
      <polyline points="${pts.map(([a, b]) => `${X(a).toFixed(1)},${Y(b).toFixed(1)}`).join(" ")}" fill="none" stroke="${AMBER}" stroke-width="2" stroke-linejoin="round"/>
      <circle cx="${X(0)}" cy="${Y(0)}" r="3.5" fill="var(--card)" stroke="var(--sub)" stroke-width="1.5"/>
      ${marks.map(({ p, i }) => `<circle cx="${X(dx[i])}" cy="${Y(dy[i])}" r="${i === tm.length - 1 ? 4 : 2}" fill="${AMBER}"/>` +
        (i === 0 || i === tm.length - 1 ? `<text x="${X(dx[i]) + (X(dx[i]) > W - 34 ? -5 : 5)}" y="${Y(dy[i]) + (i ? 12 : -4)}" text-anchor="${X(dx[i]) > W - 34 ? "end" : "start"}" font-size="9" font-weight="700" fill="${AMBER}">${p.t}</text>` : "")).join("")}
    </svg>
    <div class="cy-axis">金利→</div>`;
  }

  window.renderCycle = function (d) {
    const P = Object.fromEntries(d.phases.map(p => [p.key, p]));
    const now = P[d.now.phase], best = P[d.best_today];
    const head = `いま資金が向かっているのは<b>${esc(now.label)}相場</b>（${esc(now.desc)}）。` +
      `${d.intraday ? "今日はここまで" : "前日は"}<b>${esc(best.label)}相場</b>が最も強い（${sg(best.today)}）。`;
    const rows = d.phases.map(p => `<tr class="${p.key === d.now.phase ? "on" : ""}"><td><i style="background:${p.color}"></i>${esc(p.label)}</td>
      ${["today", "w1", "m1"].map(k => `<td class="r" style="color:${col(p[k])}">${sg(p[k])}</td>`).join("")}</tr>`).join("");
    return `<div class="card cy">
      <div class="row"><b class="cy-title">相場サイクル</b><span class="muted">日本・TOPIX比 ・ ${esc(d.asof)}</span></div>
      <p class="cy-head">${head}</p>
      <div class="cy-figs"><div class="cy-left">${clock(d)}</div>
        <div class="cy-right">${zoom(d)}<div class="muted cy-cap">今日の動き（拡大）<br>白丸・点線＝前日の位置</div></div></div>
      <table class="cy-tbl"><tr><th>局面</th><th class="r">今日</th><th class="r">1週</th><th class="r">1ヶ月</th></tr>${rows}</table>
      <details class="muted cy-note"><summary>見かた</summary>
        各局面の業種バスケット（等ウェイト）とTOPIXの騰落率の差。位置は直近${d.window}営業日の差を4方向に足したもので、白い線は過去40日の軌跡（薄い方が古い）。
        金融→業績→逆金融→逆業績と時計回りに回るのが教科書どおりの動き。上げ=赤、下げ=緑。売買の合図ではありません。
      </details>
    </div>`;
  };

  window.loadCycle = async function (el, url = "cycle.json") {
    try {
      const r = await fetch(url + "?t=" + Date.now(), { cache: "no-store" });
      if (!r.ok) throw new Error(r.status);
      el.innerHTML = window.renderCycle(await r.json());
    } catch (e) { el.innerHTML = ""; }
  };
})();
