/* スイング通知アプリ（PWA）。データは毎日1回 data.json に入る。自動売買はしない。 */
"use strict";
const CFG = window.KABU || {};
const $ = (s, el = document) => el.querySelector(s);
const view = $("#view"), sheet = $("#sheet"), sheetBody = $("#sheet-body");
const TITLES = { today: "今日", hold: "保有", cand: "候補", log: "記録", more: "その他" };
let D = null, tab = "today", candStyle = "dip";

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const yen = v => v == null ? "—" : Math.round(v).toLocaleString("ja-JP");
const pct = (v, d = 1) => v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(d) + "%";
const assets = () => Number(localStorage.getItem("assets") || 0);

// ---------- データ ----------
async function load(force) {
  try {
    const r = await fetch("data.json" + (force ? "?t=" + Date.now() : ""), { cache: force ? "no-store" : "default" });
    if (!r.ok) throw new Error(r.status);
    D = await r.json();
    localStorage.setItem("data", JSON.stringify(D));
  } catch (e) {
    const c = localStorage.getItem("data");
    if (c) D = JSON.parse(c);
  }
  $("#asof").textContent = D ? `${D.asof} 引けの判定 ・ 更新 ${D.generated.slice(5)}` : "データがまだありません";
  render();
}

// ---------- 株数の計算（1回の損失を総資産の1%以内・1銘柄15%まで） ----------
function sizing(close, stop) {
  const a = assets();
  if (!a || !close || !stop || close <= stop) return null;
  const rk = D.rules.risk_per_trade * a, risk1 = close - stop;
  const q = Math.max(0, Math.min(Math.floor(rk / risk1), Math.floor(a * D.rules.max_weight / close)));
  return { qty: q, cost: q * close, loss: q * risk1 };
}

// ---------- チャート（SVG） ----------
function chart(s, lines = {}) {
  if (!s || !s.c || !s.c.length) return "";
  const W = 340, H = 150, pad = 4, n = s.c.length;
  const vals = [...s.c, ...s.s200, ...s.s25, ...Object.values(lines)].filter(v => v != null);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const m = (hi - lo) * 0.06 || 1; lo -= m; hi += m;
  const x = i => pad + (W - 2 * pad) * i / (n - 1), y = v => H - pad - (H - 2 * pad) * (v - lo) / (hi - lo);
  const path = arr => arr.map((v, i) => v == null ? "" : `${i && arr[i - 1] != null ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const hl = (v, col, lab) => v == null ? "" :
    `<line x1="${pad}" x2="${W - pad}" y1="${y(v)}" y2="${y(v)}" stroke="${col}" stroke-width="1" stroke-dasharray="4 3"/>` +
    `<text x="${W - pad - 2}" y="${y(v) - 3}" text-anchor="end" font-size="10" fill="${col}">${lab} ${yen(v)}</text>`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="株価チャート">
    <path d="${path(s.s200)}" fill="none" stroke="#f47230" stroke-width="1.5"/>
    <path d="${path(s.s25)}" fill="none" stroke="#00b894" stroke-width="1.5"/>
    <path d="${path(s.c)}" fill="none" stroke="var(--blue)" stroke-width="2"/>
    ${hl(lines.stop, "var(--red)", "損切り")}${hl(lines.target, "var(--green)", "目標")}${hl(lines.buy, "var(--sub)", "買値")}
  </svg>
  <div class="muted">${esc(s.d[0])}〜${esc(s.d[n - 1])}　<span style="color:var(--blue)">━ 終値</span>　<span style="color:#00b894">━ 25日線</span>　<span style="color:#f47230">━ 200日線</span></div>`;
}

// ---------- 画面 ----------
const allBuys = () => Object.entries(D.candidates).flatMap(([st, v]) => v.rows.filter(r => r.state === "買いシグナル").map(r => ({ ...r, st, label: v.label })));

function viewToday() {
  const sells = D.holdings.filter(h => h.sell), buys = allBuys(), st = D.status;
  const full = st.swing_open >= st.swing_cap;
  let h = "";
  if (sells.length) {
    h += `<h2>売り（明日の寄付き）</h2>`;
    h += sells.map(x => `<div class="banner sell tap" data-hold="${x.id}">${esc(x.name)}　${esc(x.reasons.join("・"))}${x.paper ? "（練習）" : ""}<br><span style="font-weight:400">終値 ${yen(x.close)}円 ／ 損益 ${pct(x.pl_pct)}</span></div>`).join("");
  } else {
    h += `<div class="banner ok">売りはありません${D.holdings.length ? `（保有 ${D.holdings.length}銘柄はすべて続行）` : ""}</div>`;
  }
  h += `<div class="banner ${st.market_weak ? "warn" : "ok"}">${st.market_weak ? "⚠ " : ""}${esc(st.message)}・いま ${st.swing_open}/${st.swing_cap}</div>`;
  h += `<h2>買いシグナル（明日の寄付きで S株）</h2>`;
  if (!buys.length) h += `<div class="empty">今日はありません。待つのも仕事。</div>`;
  if (buys.length && full) h += `<div class="banner warn">同時保有の上限なので見送り</div>`;
  h += buys.map(r => buyCard(r)).join("");
  if (!assets()) h += `<p class="muted">「その他」で総資産を入れると、買う株数が出ます。</p>`;
  h += `<p class="muted">決算日・権利落ち日は見込みです。注文前に会社のIRで確かめる。</p>`;
  h += `<div id="cycle-slot"></div>`;
  return h;
}

function buyCard(r) {
  const z = sizing(r.close, r.stop);
  return `<div class="card tap" data-cand="${r.st}:${r.code}">
    <div class="row"><div><span class="name">${esc(r.name)}</span><span class="code">${r.code}</span></div><span class="chip buy">${esc(r.label)}</span></div>
    <div class="grid3"><div><small>終値</small><b>${yen(r.close)}</b></div><div><small>損切り</small><b>${yen(r.stop)}</b></div><div><small>目標</small><b>${yen(r.target)}</b></div></div>
    <div class="muted" style="margin-top:6px">利回り ${r.yield ?? "—"}% ・ RSI ${r.rsi ?? "—"}${r.ext ? ` ・ <span class="chip pass">外部${esc(r.ext)}</span>` : ""}${r.warn ? ` ・ ⚠${esc(r.warn)}` : ""}</div>
    ${z ? `<div class="muted">→ <b class="num">${z.qty}株</b>（約${yen(z.cost)}円・損切りなら −${yen(z.loss)}円）</div>` : ""}
  </div>`;
}

function viewHold() {
  const hs = D.holdings;
  if (!hs.length) return `<div class="empty">保有はありません。<br>買ったら「記録」から入れてください。</div>`;
  return hs.map(x => {
    const pos = (x.stop != null && x.target != null && x.close != null) ? Math.max(0, Math.min(100, (x.close - x.stop) / (x.target - x.stop) * 100)) : null;
    return `<div class="card tap" data-hold="${x.id}">
      <div class="row"><div><span class="name">${esc(x.name)}</span><span class="code">${x.code}</span></div>
        <span>${x.paper ? '<span class="chip paper">練習</span>' : ""}<span class="chip ${x.sell ? "sell" : "wait"}">${x.sell ? "売り" : "続行"}</span></span></div>
      <div class="row" style="margin-top:4px"><span class="muted">${esc(x.style || (x.strategy === "core" ? "コア" : "スイング"))}・${x.held_days ?? "—"}営業日目</span>
        <span class="big" style="color:${(x.pl_pct || 0) >= 0 ? "var(--green)" : "var(--red)"}">${pct(x.pl_pct)}</span></div>
      ${pos != null ? `<div class="bar"><i style="left:calc(${pos}% - 2px)"></i></div><div class="row muted"><span>損切り ${yen(x.stop)}</span><span>終値 ${yen(x.close)}</span><span>目標 ${yen(x.target)}</span></div>` : ""}
      ${x.sell ? `<div style="color:var(--red);font-weight:700;margin-top:4px">${esc(x.reasons.join("・"))} → 明日の寄付きで売り</div>` : ""}
      ${x.note ? `<div class="muted">${esc(x.note)}</div>` : ""}
    </div>`;
  }).join("");
}

function viewCand() {
  const c = D.candidates;
  let h = `<div class="seg">${Object.entries(c).map(([k, v]) => `<button data-style="${k}" class="${k === candStyle ? "on" : ""}">${esc(v.label)}</button>`).join("")}</div>`;
  const v = c[candStyle];
  h += `<details class="card"><summary class="muted">この型の条件（${v.conditions.length}個）</summary>${v.conditions.map(x => `<div class="cond"><i>✓</i>${esc(x)}</div>`).join("")}</details>`;
  if (!v.rows.length) return h + `<div class="empty">いま条件に近い銘柄はありません。</div>`;
  h += v.rows.map(r => `<div class="card tap" data-cand="${candStyle}:${r.code}">
    <div class="row"><div><span class="name">${esc(r.name)}</span><span class="code">${r.code}</span></div>
      <span class="chip ${r.state === "買いシグナル" ? "buy" : "wait"}">${esc(r.state)}</span></div>
    <div class="muted">終値 ${yen(r.close)} ・ 利回り ${r.yield ?? "—"}% ・ RSI ${r.rsi ?? "—"}${r.ext ? ` ・ 外部${esc(r.ext)}` : ""}</div>
  </div>`).join("");
  h += `<h2>業種の資金フロー</h2><div class="card"><table class="sec">${D.sectors.slice(0, 8).map(s => `<tr><td>${esc(s.name)}</td><td class="r">${pct(s.rs20)}</td><td class="r"><span class="chip ${s.state === "流入" ? "buy" : s.state === "流出" ? "sell" : "wait"}">${s.state}</span></td></tr>`).join("")}</table>
    <p class="muted">上位8業種（20日の相対騰落）</p></div>`;
  return h;
}

function viewLog(pre = {}) {
  const side = pre.side || "buy";
  const opts = D.holdings.map(h => `<option value="${h.code}" ${pre.code === h.code ? "selected" : ""}>${esc(h.name)}（${h.code}）${h.paper ? "練習" : ""}</option>`).join("");
  return `<div class="seg"><button data-side="buy" class="${side === "buy" ? "on" : ""}">買った</button><button data-side="sell" class="${side === "sell" ? "on" : ""}">売った</button></div>
  <form id="rec" class="card">
    <input type="hidden" name="side" value="${side}"><input type="hidden" name="name" value="${esc(pre.name || "")}">
    ${side === "buy" ? `
      <label>コード</label><input name="code" inputmode="numeric" required value="${esc(pre.code || "")}" placeholder="5363">
      <div class="two"><div><label>買値</label><input name="price" inputmode="decimal" required value="${pre.price ?? ""}"></div>
        <div><label>株数</label><input name="qty" inputmode="decimal" required value="${pre.qty ?? ""}"></div></div>
      <div class="two"><div><label>損切り</label><input name="stop" inputmode="decimal" value="${pre.stop ?? ""}"></div>
        <div><label>目標</label><input name="target" inputmode="decimal" value="${pre.target ?? ""}"></div></div>
      <label>型</label><select name="pattern">${[["dip", "①押し目買い"], ["kenri", "②権利取り前"], ["rotation", "③ローテーション"], ["pead", "観察: 決算後の上昇"], ["", "コア（長期）"]].map(([k, l]) => `<option value="${k}" ${pre.pattern === k ? "selected" : ""}>${l}</option>`).join("")}</select>
      <label><input type="checkbox" name="paper" style="width:auto" ${pre.paper !== false ? "checked" : ""}> 練習（お金は入れていない）</label>`
    : `
      <label>銘柄</label><select name="code" required>${opts || "<option value=''>保有なし</option>"}</select>
      <label>売値</label><input name="price" inputmode="decimal" required value="${pre.price ?? ""}">
      <label>理由</label><select name="reason">${["利確", "損切り", "決算前", "権利落ち前", "期限", "業種の資金流出", "減配", "割高", "その他"].map(x => `<option ${pre.reason === x ? "selected" : ""}>${x}</option>`).join("")}</select>
      <label>ルール通りだった？</label><select name="rule_ok"><option value="yes">はい</option><option value="no">いいえ（反省メモへ）</option></select>`}
    <label>メモ</label><input name="note" value="${esc(pre.note || "")}">
    <button class="btn" type="submit">記録する</button>
    <div id="rec-out"></div>
  </form>
  <p class="muted">記録は GitHub の journal/trades.csv に保存され、次の夜の判定から反映されます。</p>`;
}

function viewMore() {
  const r = D.review || {};
  return `<h2>成績</h2><div class="card"><div class="grid3">
      <div><small>決済した回数</small><b>${r.closed ?? 0}</b></div><div><small>勝率</small><b>${r.win_rate != null ? r.win_rate + "%" : "—"}</b></div><div><small>平均</small><b>${pct(r.avg_ret, 2)}</b></div>
      <div><small>今月の損益</small><b>${yen(r.month_pl)}</b></div><div><small>累計の損益</small><b>${yen(r.total_pl)}</b></div><div><small>ルール違反</small><b>${r.rule_breaks ?? 0}</b></div></div>
    <p class="muted">練習の決済 ${r.paper_closed ?? 0}回（目標: 3月末までに20回・違反ゼロ）</p></div>
  <h2>総資産（株数の計算に使う・この端末にだけ保存）</h2>
  <div class="card"><input id="assets" inputmode="numeric" value="${assets() || ""}" placeholder="例 300000"><button class="btn sub2" id="save-assets">保存</button></div>
  <h2>通知</h2>
  <div class="card" id="push-box">
    <p class="muted">毎日 18時すぎ、売り・買いがあった日だけ届きます。iPhone はホーム画面に追加したアプリからだけオンにできます。</p>
    <button class="btn" id="push-on">通知をオンにする</button><div id="push-out"></div>
  </div>
  <h2>守り（例外なし）</h2>
  <div class="card">${["決算を跨がない（5営業日前に売る）", "損切り価格は下げない", "ナンピンしない", "月初から−2%で、その月は新規スイング停止", "記録しない売買はしない"].map(x => `<div class="cond"><i>✓</i>${x}</div>`).join("")}</div>`;
}

// ---------- 詳細シート ----------
function openCand(st, code) {
  const v = D.candidates[st], r = v.rows.find(x => x.code === code);
  if (!r) return;
  const z = sizing(r.close, r.stop);
  sheetBody.innerHTML = `<div class="row"><div><span class="name">${esc(r.name)}</span><span class="code">${r.code}</span></div><span class="chip ${r.state === "買いシグナル" ? "buy" : "wait"}">${esc(r.state)}</span></div>
    ${chart(r.chart, { stop: r.stop, target: r.target })}
    <div class="grid3"><div><small>終値</small><b>${yen(r.close)}</b></div><div><small>損切り</small><b>${yen(r.stop)}</b></div><div><small>目標</small><b>${yen(r.target)}</b></div>
      <div><small>利回り</small><b>${r.yield ?? "—"}%</b></div><div><small>決算まで</small><b>${r.earn_days ?? "不明"}</b></div><div><small>権利落ちまで</small><b>${r.exdiv_days ?? "不明"}</b></div></div>
    ${z ? `<p>株数の目安: <b>${z.qty}株</b>（約${yen(z.cost)}円・損切りなら −${yen(z.loss)}円）</p>` : ""}
    ${r.warn ? `<p style="color:var(--amber)">⚠ ${esc(r.warn)}</p>` : ""}
    <h2>${esc(v.label)}の条件</h2>${v.conditions.map(x => `<div class="cond"><i>✓</i>${esc(x)}</div>`).join("")}
    <button class="btn" id="to-buy">買ったので記録する</button>`;
  $("#to-buy").onclick = () => { sheet.close(); go("log", { side: "buy", code: r.code, name: r.name, price: r.close, qty: z ? z.qty : "", stop: r.stop, target: r.target, pattern: st }); };
  sheet.showModal(); document.activeElement?.blur(); sheet.scrollTop = 0;
}

function openHold(id) {
  const x = D.holdings.find(h => h.id === Number(id));
  if (!x) return;
  sheetBody.innerHTML = `<div class="row"><div><span class="name">${esc(x.name)}</span><span class="code">${x.code}</span></div><span class="big">${pct(x.pl_pct)}</span></div>
    ${chart(x.chart, { stop: x.stop, target: x.target, buy: x.buy })}
    <div class="grid3"><div><small>買値</small><b>${yen(x.buy)}</b></div><div><small>終値</small><b>${yen(x.close)}</b></div><div><small>株数</small><b>${x.qty}</b></div>
      <div><small>保有</small><b>${x.held_days ?? "—"}日</b></div><div><small>決算まで</small><b>${x.earn_days ?? "不明"}</b></div><div><small>権利落ちまで</small><b>${x.exdiv_days ?? "不明"}</b></div></div>
    <p>${x.sell ? `<b style="color:var(--red)">${esc(x.reasons.join("・"))} → 明日の寄付きで売り</b>` : "売りの条件にはまだ届いていません。"}</p>
    <button class="btn" id="to-sell">売ったので記録する</button>`;
  $("#to-sell").onclick = () => { sheet.close(); go("log", { side: "sell", code: x.code, price: x.close, reason: (x.reasons[0] || "").replace(/（.*/, "").replace("権利落ち2日前", "権利落ち前").replace("業種が資金流出に転じた", "業種の資金流出") }); };
  sheet.showModal(); document.activeElement?.blur(); sheet.scrollTop = 0;
}

// ---------- 記録の送信 ----------
async function submitRecord(form) {
  const f = Object.fromEntries(new FormData(form));
  f.paper = form.paper ? (form.paper.checked ? "yes" : "no") : "no";
  const out = $("#rec-out");
  out.innerHTML = `<p class="muted">送信中…</p>`;
  try {
    const r = await fetch("api/record", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(f) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || r.status);
    out.innerHTML = `<p style="color:var(--green);font-weight:700">記録しました。数分で journal に入ります。</p>`;
    form.reset();
  } catch (e) {
    const cmd = f.side === "buy"
      ? `python -m kabu_sys log buy ${f.code} ${f.price} ${f.qty} --strategy ${f.pattern ? "swing" : "core"}${f.pattern ? " --pattern " + f.pattern : ""}${f.stop ? " --stop " + f.stop : ""}${f.target ? " --target " + f.target : ""}${f.paper === "yes" ? " --paper" : ""}${f.note ? ` --note "${f.note}"` : ""}`
      : `python -m kabu_sys log sell ${f.code} ${f.price} --reason ${f.reason} --rule-ok ${f.rule_ok}${f.note ? ` --note "${f.note}"` : ""}`;
    out.innerHTML = `<p style="color:var(--red)">送れませんでした（${esc(e.message)}）。PCでこのコマンドを実行してください:</p><pre>${esc(cmd)}</pre>`;
  }
}

// ---------- 通知の登録 ----------
function b64u(s) { const p = "=".repeat((4 - s.length % 4) % 4), b = atob((s + p).replace(/-/g, "+").replace(/_/g, "/")); return Uint8Array.from(b, c => c.charCodeAt(0)); }
async function pushOn() {
  const out = $("#push-out");
  try {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) throw new Error("この画面では通知が使えません。Safari の共有ボタン →「ホーム画面に追加」で入れたアプリから開いてください（iOS 16.4以上）。");
    if (!CFG.vapidPublicKey) throw new Error("サーバーの鍵（VAPID）がまだ設定されていません。");
    const perm = await Notification.requestPermission();
    if (perm !== "granted") throw new Error("通知が許可されませんでした。設定アプリ → 通知 から許可してください。");
    const reg = await navigator.serviceWorker.ready;
    const sub = (await reg.pushManager.getSubscription()) || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64u(CFG.vapidPublicKey) });
    const json = JSON.stringify(sub);
    out.innerHTML = `<p>通知の宛先ができました（最初の1回だけ）。下の文字列を GitHub の Secrets に <b>PUSH_SUBSCRIPTION</b> として保存してください。</p><pre id="subjson">${esc(json)}</pre><button class="btn sub2" id="copy-sub">コピー</button>`;
    const cp = $("#copy-sub"); if (cp) cp.onclick = () => navigator.clipboard.writeText(json).then(() => cp.textContent = "コピーしました");
  } catch (e) { out.innerHTML = `<p style="color:var(--red)">${esc(e.message)}</p>`; }
}

// ---------- 画面切り替え ----------
function go(t, pre) {
  tab = t;
  document.querySelectorAll(".tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === t));
  $("#title").textContent = TITLES[t];
  render(pre);
  scrollTo(0, 0);
}
function render(pre) {
  if (!D) { view.innerHTML = `<div class="empty">データがまだありません。<br>夜の更新を待ってください。</div>`; return; }
  view.innerHTML = { today: viewToday, hold: viewHold, cand: viewCand, log: () => viewLog(pre), more: viewMore }[tab]();
  if (tab === "today" && window.loadCycle) loadCycle($("#cycle-slot"));
  if (tab === "log") $("#rec").onsubmit = e => { e.preventDefault(); submitRecord(e.target); };
  if (tab === "more") {
    $("#save-assets").onclick = () => { localStorage.setItem("assets", $("#assets").value.replace(/[^\d]/g, "")); $("#save-assets").textContent = "保存しました"; };
    $("#push-on").onclick = pushOn;
  }
}
view.addEventListener("click", e => {
  const c = e.target.closest("[data-cand]"), h = e.target.closest("[data-hold]");
  const s = e.target.closest("[data-style]"), sd = e.target.closest("[data-side]");
  if (c) { const [st, code] = c.dataset.cand.split(":"); openCand(st, code); }
  else if (h) openHold(h.dataset.hold);
  else if (s) { candStyle = s.dataset.style; render(); }
  else if (sd) render({ side: sd.dataset.side });
});
document.querySelectorAll(".tabs button").forEach(b => b.onclick = () => go(b.dataset.tab));
$("#reload").onclick = () => load(true);
sheet.addEventListener("click", e => { if (e.target === sheet) sheet.close(); });

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");
const hashTab = location.hash.slice(1);
if (TITLES[hashTab]) go(hashTab);
load(true);
