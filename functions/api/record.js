// Cloudflare Pages Function: アプリの「記録する」→ GitHub Actions の record.yml を起動して journal/trades.csv に書く。
// 必要な環境変数（Cloudflare Pages の Settings → Variables and Secrets）:
//   GITHUB_TOKEN  … このリポジトリだけ Actions: Read and write の fine-grained token（Secret として保存）
//   GITHUB_REPO   … 例 newalwayg-create/kabu
//   GITHUB_REF    … 記録を書くブランチ（例 main）
const NUM = /^\d+(\.\d+)?$/;
const PATTERNS = ["", "dip", "kenri", "rotation", "pead"];
const REASONS = ["利確", "損切り", "決算前", "権利落ち前", "期限", "業種の資金流出", "減配", "割高", "その他"];

export async function onRequestPost({ request, env }) {
  let f;
  try { f = await request.json(); } catch { return json({ error: "JSONではありません" }, 400); }
  const side = f.side;
  if (!["buy", "sell"].includes(side)) return json({ error: "side" }, 400);
  if (!/^[0-9A-Z]{4}$/.test(String(f.code || ""))) return json({ error: "コードは4桁" }, 400);
  if (!NUM.test(String(f.price || ""))) return json({ error: "値段" }, 400);
  if (side === "buy" && !NUM.test(String(f.qty || ""))) return json({ error: "株数" }, 400);
  for (const k of ["stop", "target"]) if (f[k] && !NUM.test(String(f[k]))) return json({ error: k }, 400);
  if (!PATTERNS.includes(f.pattern || "")) return json({ error: "型" }, 400);
  if (side === "sell" && !REASONS.includes(f.reason)) return json({ error: "理由" }, 400);
  const inputs = {
    side, code: String(f.code), price: String(f.price), qty: String(f.qty || ""),
    stop: String(f.stop || ""), target: String(f.target || ""), pattern: f.pattern || "",
    paper: f.paper === "yes" ? "yes" : "no", reason: f.reason || "", rule_ok: f.rule_ok === "no" ? "no" : "yes",
    name: String(f.name || "").replace(/[\r\n"`$\\]/g, " ").slice(0, 40),
    note: String(f.note || "").replace(/[\r\n"`$\\]/g, " ").slice(0, 120),
  };
  const r = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/record.yml/dispatches`, {
    method: "POST",
    headers: { Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: "application/vnd.github+json", "User-Agent": "swing-app", "X-GitHub-Api-Version": "2022-11-28" },
    body: JSON.stringify({ ref: env.GITHUB_REF || "main", inputs }),
  });
  if (r.status !== 204) return json({ error: `GitHub ${r.status}` }, 502);
  return json({ ok: true });
}

const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json" } });
