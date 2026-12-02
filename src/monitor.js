// Read-only private monitoring. Never expose raw heartbeat messages, paths,
// credentials, roster content or command-control privileges.
const AUTH = new Set(["authenticated", "sign_in_required", "unknown"]);
const integer = (v) => typeof v === "number" && Number.isSafeInteger(v) && v >= 0 ? v : null;
const timestamp = (v, now) => { const n = integer(v); return n && n <= now + 60 ? n : null; };
export function normalizeMonitor(value, now) {
  const v = value && typeof value === "object" ? value : {};
  return {
    sharepoint_auth: AUTH.has(v.sharepoint_auth) ? v.sharepoint_auth : "unknown",
    auth_checked_at: timestamp(v.auth_checked_at, now),
    last_authenticated_at: timestamp(v.last_authenticated_at, now),
    last_successful_automatic_update: timestamp(v.last_successful_automatic_update, now),
    failed_download_count: integer(v.failed_download_count),
    indexing_error_count: integer(v.indexing_error_count),
  };
}
const localHour = new Intl.DateTimeFormat("en-AU", {
  timeZone: "Australia/Sydney", hour: "2-digit", hourCycle: "h23",
});
export function nextScheduled(now, hours) {
  for (let i = 0; i < 26; i++) {
    const t = Math.floor(now / 3600) * 3600 + (i + 1) * 3600;
    if (hours.includes(Number(localHour.format(new Date(t * 1000))))) return t;
  }
  return null;
}
export function monitorSnapshot(heartbeat, now) {
  const hb = heartbeat && typeof heartbeat === "object" ? heartbeat : {};
  const seen = timestamp(hb.last_seen, now);
  const online = hb.worker_online === true && seen !== null && now - seen <= 900;
  const v = normalizeMonitor(hb.monitor, now);
  const authFresh = online && v.auth_checked_at !== null && now - v.auth_checked_at <= 43200;
  // Online/idle or successful uploads alone do not prove authentication.
  const auth = authFresh ? v.sharepoint_auth : "unknown";
  return {
    schema_version: 1,
    checked_at: now,
    worker_online: online,
    updater_state: online ? (["idle", "updating", "starting", "error", "waiting", "sign_in_required"].includes(hb.state) ? hb.state : "unknown") : "offline",
    last_seen: seen,
    build: integer(hb.build),
    sharepoint_auth: auth,
    last_reported_auth: v.sharepoint_auth,
    auth_checked_at: v.auth_checked_at,
    last_authenticated_at: v.last_authenticated_at,
    last_successful_automatic_update: v.last_successful_automatic_update,
    next_spr_roster_update: nextScheduled(now, [8,12,16,22]),
    next_roc_update: nextScheduled(now, [12]),
    failed_download_count: v.failed_download_count,
    indexing_error_count: v.indexing_error_count,
  };
}
const response = (body, status=200) => new Response(JSON.stringify(body), {
  status, headers: {"content-type":"application/json; charset=UTF-8","cache-control":"no-store","x-content-type-options":"nosniff"},
});
export async function privateMonitor(request, env) {
  const key = env.SPR_MONITOR_READ_KEY;
  if (typeof key !== "string" || key.length < 32 || key === env.SPR_COMMAND_KEY)
    return response({error:"monitor_not_configured"},503);
  const supplied = request.headers.get("authorization") || "";
  const encoder = new TextEncoder();
  const [a,b] = await Promise.all([supplied, "Bearer " + key].map(async value =>
    new Uint8Array(await crypto.subtle.digest("SHA-256", encoder.encode(value)))));
  let diff = 0;
  for (let i=0; i<a.length; i++) diff |= a[i] ^ b[i];
  if (diff !== 0) return response({error:"unauthorized"},401);
  let hb;
  try {
    const raw = await env.SPR_COMMANDS.get("heartbeat");
    hb = raw ? JSON.parse(raw) : null;
  } catch { return response({error:"heartbeat_unavailable"},503); }
  return response(monitorSnapshot(hb, Math.floor(Date.now()/1000)));
}
