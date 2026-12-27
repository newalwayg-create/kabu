// Cloudflare Pages Function: アプリ全体に「合言葉」の鍵をかける（Cloudflare Access の代わり。カード登録なしで使える）。
// 必要な設定（PCで1回だけ）:
//   npx wrangler pages secret put APP_PASSWORD --project-name kabu-swing
// 合言葉が正しければ、長持ちするクッキーを渡す。以後はそのクッキーがある端末だけが、画面・データ・記録ボタンを使える。
// 合言葉が未設定のときは、誰も入れない（鍵が開きっぱなしにならないように）。

const COOKIE = "kabu_auth";
const MAX_AGE = 60 * 60 * 24 * 400; // 400日
const LOGIN_PATH = "/__login";
// ホーム画面に追加するときに Safari がクッキーなしで取りに来るもの。中身は秘密ではない。
const PUBLIC = [/^\/manifest\.webmanifest$/, /^\/icons\/[\w.-]+\.png$/, /^\/sw\.js$/];

async function token(password) {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey("raw", enc.encode(password), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode("kabu-auth-v1"));
  return [...new Uint8Array(sig)].map(b => b.toString(16).padStart(2, "0")).join("");
}

function same(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

function readCookie(request, name) {
  const h = request.headers.get("Cookie") || "";
  for (const part of h.split(/;\s*/)) {
    const i = part.indexOf("=");
    if (i > 0 && part.slice(0, i) === name) return part.slice(i + 1);
  }
  return "";
}

function loginPage(message, status = 401) {
  const html = `<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="スイング">
<link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/icons/icon-180.png">
<title>スイング</title>
<style>body{font-family:-apple-system,system-ui,sans-serif;background:#f5f6f8;color:#111;margin:0;padding:18vh 24px;}
@media(prefers-color-scheme:dark){body{background:#111214;color:#eee}}
h1{font-size:22px;margin:0 0 6px}p{color:#888;margin:0 0 18px;font-size:14px}
input,button{font-size:17px;width:100%;box-sizing:border-box;padding:12px;border-radius:10px;border:1px solid #ccc;margin-bottom:10px}
button{background:#2f6fed;color:#fff;border:0;font-weight:600}.err{color:#d33}</style></head>
<body><h1>スイング</h1><p>${message}</p>
<form method="post" action="${LOGIN_PATH}"><input type="password" name="password" autocomplete="current-password" placeholder="合言葉" required autofocus>
<button type="submit">開く</button></form></body></html>`;
  return new Response(html, { status, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } });
}

export async function onRequest(context) {
  const { request, env, next } = context;
  const url = new URL(request.url);
  const pw = env.APP_PASSWORD || "";

  if (PUBLIC.some(re => re.test(url.pathname))) return next();

  if (!pw) return loginPage('<span class="err">合言葉がまだ設定されていません（APP_PASSWORD）。</span>', 503);
  const good = await token(pw);

  if (url.pathname === LOGIN_PATH && request.method === "POST") {
    let given = "";
    try { given = String((await request.formData()).get("password") || ""); } catch (_) { /* 空のまま */ }
    if (!same(await token(given), good)) {
      await new Promise(r => setTimeout(r, 800)); // 当てずっぽうを遅くする
      return loginPage('<span class="err">合言葉がちがいます。</span>');
    }
    return new Response(null, {
      status: 303,
      headers: {
        Location: "/",
        "Set-Cookie": `${COOKIE}=${good}; Max-Age=${MAX_AGE}; Path=/; HttpOnly; Secure; SameSite=Lax`,
        "Cache-Control": "no-store",
      },
    });
  }

  if (same(readCookie(request, COOKIE), good)) return next();

  if (url.pathname.startsWith("/api/") || url.pathname.endsWith(".json")) {
    return new Response(JSON.stringify({ error: "合言葉が必要です" }), {
      status: 401, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
    });
  }
  return loginPage("合言葉を入れてください。一度入れれば、この端末では当分聞かれません。");
}
