// Prueba del reproductor: node probar.cjs [url]  (usa el playwright de bienvenida + Chrome del sistema)
const { chromium } = require("/Users/aelidrisi/Proyectos Adil/bienvenida/node_modules/playwright");
const URL = process.argv[2] || "http://localhost:8765/verbos/escuchar/";
(async () => {
  const b = await chromium.launch({ channel: "chrome", args: ["--autoplay-policy=no-user-gesture-required"] });
  const p = await b.newPage({ viewport: { width: 390, height: 844 } });
  const errores = []; p.on("pageerror", e => errores.push(e.message)); p.on("console", m => m.type() === "error" && errores.push(m.text()));
  await p.goto(URL); await p.waitForSelector("#caps li");
  console.log("sesiones:", await p.$$eval("#caps li", l => l.length), "| duración:", await p.textContent("#durTotal"));
  await p.click("#play"); await p.waitForTimeout(2500);
  console.log("suena:", await p.evaluate(() => !document.getElementById("au").paused && document.getElementById("au").currentTime > 1));
  await p.click("#caps li:nth-child(3)"); await p.waitForTimeout(1500);
  console.log("cap 3 →", await p.textContent("#tCap"), "| tarjeta:", (await p.textContent("#card")).trim().slice(0, 60));
  // saltar a una pregunta: antes de la respuesta debe estar oculta y luego visible
  const g = await p.evaluate(() => fetch("guion.json").then(r => r.json()));
  const q = g.tarjetas.find(c => c.tipo === "frase" && c.r && c.t > 2000);
  await p.evaluate(t => { const a = document.getElementById("au"); a.currentTime = t; }, q.t + 0.5); await p.waitForTimeout(800);
  console.log("pregunta:", q.q, "| oculta:", await p.$eval(".a", e => e.classList.contains("oculta")));
  await p.evaluate(t => { document.getElementById("au").currentTime = t; }, q.r + 0.3); await p.waitForTimeout(900);
  console.log("respuesta visible:", !(await p.$eval(".a", e => e.classList.contains("oculta"))), (await p.textContent(".a")));
  await p.screenshot({ path: __dirname + "/cache/captura.png", fullPage: false });
  await p.click("#play"); await p.waitForTimeout(400);
  const pos = await p.evaluate(() => +localStorage.getItem("verbos_audio_pos"));
  await p.reload(); await p.waitForSelector("#caps li"); await p.waitForTimeout(1500);
  console.log("reanuda en", Math.round(pos), "→", Math.round(await p.evaluate(() => document.getElementById("au").currentTime)));
  console.log("errores JS:", errores.length ? errores : "ninguno");
  await b.close();
})();
