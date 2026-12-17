// Single-owner private gateway. Run behind a private SSH tunnel or trusted TLS edge.
import http from "node:http";
import { createHash, timingSafeEqual } from "node:crypto";

const { MIRROR_OWNER: owner, MIRROR_PASSWORD_HASH: hash, MIRROR_GATEWAY_KEY: key } = process.env;
if (
  !/^[A-Za-z0-9_-]{1,48}$/.test(owner ?? "") ||
  ![key, hash].every((v) => /^[a-f0-9]{64}$/.test(v ?? ""))
) {
  throw new Error("Configure an owner, password digest and independent gateway key");
}
const local = new URL(process.env.MIRROR_ORIGIN || "http://127.0.0.1:3400");
if (
  local.origin !== (process.env.MIRROR_ORIGIN || "http://127.0.0.1:3400") ||
  (local.protocol !== "https:" && local.origin !== "http://127.0.0.1:3400")
)
  throw new Error("Invalid gateway origin");

let failures = [];
let posts = [];
const server = http.createServer({ requestTimeout: 15000, headersTimeout: 10000 }, (req, res) => {
  res.on("finish", () => {
    if (req.method === "POST" || (req.headers.authorization && res.statusCode >= 400)) {
      console.info(JSON.stringify({event:"gateway", at:new Date().toISOString(), method:req.method, status:res.statusCode}));
    }
  });
  const reject = (status) => res.writeHead(status, { "Cache-Control": "no-store" }).end();
  if (req.headers.host !== local.host || !req.url.startsWith("/") || req.url.startsWith("//"))
    return reject(403);
  if (!["GET", "HEAD", "POST"].includes(req.method)) return reject(405);
  if (req.headers.origin && req.headers.origin !== local.origin) return reject(403);
  if (req.method === "POST" && req.headers.origin !== local.origin) return reject(403);
  const auth = req.headers.authorization ?? "";
  const credentials = auth.startsWith("Basic ")
    ? Buffer.from(auth.slice(6), "base64").toString()
    : "";
  const digest = createHash("sha256")
    .update(credentials.slice(owner.length + 1))
    .digest();
  const now = Date.now();
  failures = failures.filter((t) => t > now - 60000);
  if (failures.length >= 10) return reject(429);
  if (!credentials.startsWith(owner + ":") || !timingSafeEqual(digest, Buffer.from(hash, "hex"))) {
    if (auth) failures.push(now);
    res.setHeader("WWW-Authenticate", 'Basic realm="MIRROR private", charset="UTF-8"');
    return reject(401);
  }
  if (req.method === "POST") {
    posts = posts.filter((t) => t > now - 60000);
    if (posts.length >= 40) return reject(429);
    posts.push(now);
    if (
      !req.headers["content-length"] ||
      req.headers["transfer-encoding"] ||
      Number(req.headers["content-length"]) > 16384
    )
      return reject(413);
  }
  // Construct headers from scratch. Neither the password nor cookies go upstream.
  const headers = { host: local.host, "x-mirror-gateway": key, "x-forwarded-proto": local.protocol.slice(0,-1) };
  for (const name of [
    "accept",
    "content-type",
    "content-length",
    "origin",
    "sec-fetch-site",
    "x-tsr-serverfn",
  ]) {
    if (req.headers[name]) headers[name] = req.headers[name];
  }
  // Covers the web deadlines for live scans and the longer demo replay.
  // Leave scanner timeout responses and completed partial reports intact.
  let upstreamTimedOut = false;
  const upstream = http.request(
    { hostname: "web", port: 3100, path: req.url, method: req.method, headers, timeout: 215000 },
    (response) => {
      res.writeHead(response.statusCode, {
        ...response.headers,
        "cache-control": "private, no-store",
        "x-frame-options": "DENY",
        "x-mirror-version": process.env.MIRROR_RELEASE || "8a",
        "referrer-policy": "no-referrer",
        "x-content-type-options": "nosniff",
      });
      response.on("error", () => res.destroy());
      response.pipe(res);
    },
  );
  upstream.on("timeout", () => {
    upstreamTimedOut = true;
    upstream.destroy();
  });
  upstream.on("error", () => (res.headersSent ? res.destroy() : reject(upstreamTimedOut ? 504 : 502)));
  res.on("close", () => {
    if (!res.writableFinished) upstream.destroy();
  });
  req.pipe(upstream);
});
server.maxConnections = 64;
server.listen(3400, "0.0.0.0");
for (const event of ["SIGINT", "SIGTERM"]) process.on(event, () => server.close());
