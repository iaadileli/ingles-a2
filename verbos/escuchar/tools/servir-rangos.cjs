// Servidor local con peticiones por rangos (como GitHub Pages), para probar el audio: node servir-rangos.cjs
const http = require("http"), fs = require("fs"), path = require("path");
const RAIZ = path.resolve(__dirname, "../../.."), T = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".json": "application/json", ".mp3": "audio/mpeg", ".png": "image/png", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json" };
http.createServer((q, r) => {
  let f = path.join(RAIZ, decodeURIComponent(q.url.split("?")[0]));
  if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, "index.html");
  if (!f.startsWith(RAIZ) || !fs.existsSync(f)) { r.writeHead(404); return r.end(); }
  const n = fs.statSync(f).size, tipo = T[path.extname(f)] || "application/octet-stream", m = /bytes=(\d*)-(\d*)/.exec(q.headers.range || "");
  if (m) { const a = +m[1] || 0, b = m[2] ? +m[2] : n - 1;
    r.writeHead(206, { "Content-Type": tipo, "Accept-Ranges": "bytes", "Content-Range": `bytes ${a}-${b}/${n}`, "Content-Length": b - a + 1 });
    fs.createReadStream(f, { start: a, end: b }).pipe(r);
  } else { r.writeHead(200, { "Content-Type": tipo, "Accept-Ranges": "bytes", "Content-Length": n }); fs.createReadStream(f).pipe(r); }
}).listen(8765);
