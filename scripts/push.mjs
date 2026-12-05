// app/notify.json の内容を iPhone に Web Push で送る（売り・買いがある日だけ）。
// 環境変数: VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, PUSH_SUBSCRIPTION（アプリの「その他」で出るJSON。複数なら配列）
import fs from "node:fs";
import webpush from "web-push";

const n = JSON.parse(fs.readFileSync(new URL("../app/notify.json", import.meta.url)));
if (!n.send && !process.env.PUSH_ALWAYS) { console.log("通知なし:", n.title); process.exit(0); }
const { VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, PUSH_SUBSCRIPTION } = process.env;
if (!VAPID_PUBLIC_KEY || !VAPID_PRIVATE_KEY || !PUSH_SUBSCRIPTION) { console.log("通知の設定がまだ（Secrets未設定）"); process.exit(0); }
webpush.setVapidDetails("mailto:noreply@example.com", VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY);
let subs = JSON.parse(PUSH_SUBSCRIPTION);
if (!Array.isArray(subs)) subs = [subs];
let fail = 0;
for (const s of subs) {
  try { await webpush.sendNotification(s, JSON.stringify({ title: n.title, body: n.body }), { TTL: 60 * 60 * 12 }); console.log("送信:", n.title); }
  catch (e) { fail++; console.error("送信失敗:", e.statusCode, e.body); }
}
process.exit(fail === subs.length ? 1 : 0);
