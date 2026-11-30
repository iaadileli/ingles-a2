#!/usr/bin/env python3
"""Genera el curso de audio: un MP3 único + guion.json (capítulos y tarjetas sincronizadas).
Uso: python3 generar.py [--solo N]   (necesita edge-tts y ffmpeg)"""
import hashlib, json, os, random, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
from contenido import SESIONES

AQUI = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(AQUI, "cache"); os.makedirs(CACHE, exist_ok=True)
SALIDA = os.path.dirname(AQUI)
SR = 24000
V_ES, V_EN, V_EN2 = "es-ES-ElviraNeural", "en-GB-RyanNeural", "en-GB-SoniaNeural"
PRON = {"read": "reed"}                    # infinitivo
PRON_PASADO = {"read": "red"}              # pasado/participio de read

def forma_voz(f):            # "dreamt|dreamed" -> "dreamt, or dreamed"
    return ", or ".join(f.split("|"))
def forma_ver(f):
    return " / ".join(f.split("|"))

# ---------- guion: lista de pasos (audio) + tarjetas (pantalla) ----------
class Guion:
    def __init__(s): s.pasos = []; s.tarjetas = []; s.caps = []
    def es(s, t): s._habla(V_ES, t, "+0%")
    def en(s, t, rate="+0%"): s.pasos.append(("tts", V_EN, t, rate))
    def en2(s, t, rate="+0%"): s.pasos.append(("tts", V_EN2, t, rate))
    def sil(s, seg): s.pasos.append(("sil", seg))
    def tono(s): s.pasos.append(("tono",))
    def revela(s): s.pasos.append(("revela",))
    def tarjeta(s, **k): s.pasos.append(("tarjeta", k))
    def capitulo(s, titulo): s.pasos.append(("cap", titulo))
    def _habla(s, voz, t, rate):
        # {palabras inglesas} dentro del español -> voz inglesa
        for i, trozo in enumerate(re.split(r"\{([^}]*)\}", t)):
            trozo = trozo.strip()
            if not re.search(r"\w", trozo): continue
            s.pasos.append(("tts", V_EN if i % 2 else voz, trozo, rate))

def es_inf(es):  # "coger / atrapar" -> "coger, o atrapar" ; quita paréntesis
    es = re.sub(r"\s*\(.*?\)", "", es)
    return ", o ".join(p.strip() for p in es.split("/"))

def verbo(v):
    inf, past, part, es, pe, pes, ppe, ppes, nota = v
    return dict(inf=inf, past=past, part=part, es=es, pe=pe, pes=pes, ppe=ppe, ppes=ppes, nota=nota)

def voz_en(v, frase):
    if v["inf"] == "read": return re.sub(r"\bread\b", "red", frase)
    return frase
def tres_voz(v, lento=False):
    inf = PRON.get(v["inf"], v["inf"])
    past = PRON_PASADO.get(v["inf"]) or forma_voz(v["past"])
    part = PRON_PASADO.get(v["inf"]) or forma_voz(v["part"])
    sep = "... " if lento else ", "
    return f"{inf}{sep}{past}{sep}{part}."
def tres_ver(v): return f"{v['inf']} · {forma_ver(v['past'])} · {forma_ver(v['part'])}"

def presentar(g, v):
    g.tarjeta(tipo="nuevo", es=v["es"], en=tres_ver(v), ej=v["pe"], ejes=v["pes"], nota=re.sub(r"[{}]", "", v["nota"]))
    g.es(es_inf(v["es"]) + "."); g.sil(0.5)
    g.en(tres_voz(v, True), "-20%"); g.sil(1.2)
    if v["nota"]: g.es(v["nota"]); g.sil(0.6)
    g.es("Repite."); g.sil(0.3)
    g.en(tres_voz(v), "-5%"); g.sil(3.2)
    g.en(voz_en(v, v["pe"]), "-8%"); g.sil(1.0)

# Tipos de pregunta: (pregunta española, pausa, respuesta)
def p_tres(g, v):
    g.tarjeta(tipo="pregunta", q=f"Las tres formas de «{v['es']}»", a=tres_ver(v))
    g.es(f"Las tres formas de: {es_inf(v['es'])}."); g.tono(); g.sil(5.0)
    g.revela(); g.en(tres_voz(v)); g.sil(2.8)
def p_pasado(g, v):
    g.tarjeta(tipo="pregunta", q=f"Pasado de «{v['es']}»", a=forma_ver(v["past"]))
    g.es(f"Pasado de: {es_inf(v['es'])}."); g.tono(); g.sil(3.6)
    g.revela(); g.en(PRON_PASADO.get(v["inf"]) or forma_voz(v["past"])); g.sil(1.6)
def p_part(g, v):
    g.tarjeta(tipo="pregunta", q=f"Participio de «{v['es']}»", a=forma_ver(v["part"]))
    g.es(f"Participio de: {es_inf(v['es'])}."); g.tono(); g.sil(3.6)
    g.revela(); g.en(PRON_PASADO.get(v["inf"]) or forma_voz(v["part"])); g.sil(1.6)
def p_frase_pasado(g, v):
    g.tarjeta(tipo="frase", q=v["pes"], a=v["pe"])
    g.es(f"Dilo en inglés: {v['pes']}"); g.tono(); g.sil(6.0)
    g.revela(); g.en(voz_en(v, v["pe"])); g.sil(2.8)
def p_frase_perf(g, v):
    g.tarjeta(tipo="frase", q=v["ppes"], a=v["ppe"])
    g.es(f"Dilo en inglés: {v['ppes']}"); g.tono(); g.sil(6.5)
    g.revela(); g.en(voz_en(v, v["ppe"])); g.sil(2.8)
def p_inverso(g, v):   # oye la forma en inglés -> di qué significa
    f = PRON_PASADO.get(v["inf"]) or forma_voz(v["past"])
    g.tarjeta(tipo="pregunta", q=f"¿Qué verbo es «{forma_ver(v['past'])}»?", a=f"{v['inf']} · {v['es']}")
    g.es("¿Qué verbo es?"); g.sil(0.2); g.en(f); g.tono(); g.sil(3.6)
    g.revela(); g.en(PRON.get(v["inf"], v["inf"])); g.sil(0.3); g.es(es_inf(v["es"]) + "."); g.sil(1.4)

def sesion(g, s, previos, rnd, n_total):
    vs = [verbo(v) for v in s["verbos"]]
    g.capitulo(f"{s['id']}. {s['titulo']}")
    g.tarjeta(tipo="titulo", tit=f"Sesión {s['id']} de {n_total}", sub=s["titulo"])
    g.es(f"Sesión {s['id']}: {s['titulo']}."); g.sil(0.8)
    g.tarjeta(tipo="truco", tit=s["titulo"], txt=re.sub(r"[{}]", "", s["truco"]))
    g.es(s["truco"]); g.sil(1.5)
    # Presentación con repaso espaciado: cada verbo vuelve 1, 3 y 6 verbos después.
    pend = {}
    def agenda(i, fn, v): pend.setdefault(i, []).append((fn, v))
    for i, v in enumerate(vs):
        presentar(g, v)
        agenda(i + 1, p_tres, v); agenda(i + 3, p_pasado if i % 2 else p_part, v); agenda(i + 6, p_frase_pasado, v)
        for fn, w in pend.pop(i, []):
            fn(g, w)
    resto = [x for k in sorted(pend) for x in pend[k]]
    if resto:
        g.tarjeta(tipo="aviso", tit="Seguimos repasando"); g.es("Seguimos."); g.sil(0.6)
        for fn, w in resto: fn(g, w)
    # Ronda de participios en frase (present perfect), desordenada
    g.tarjeta(tipo="aviso", tit="Ahora, con «have»"); g.es("Ahora, frases con {have} y el participio."); g.sil(0.8)
    for v in rnd.sample(vs, len(vs)): p_frase_perf(g, v)
    # Ronda rápida: oír y reconocer
    g.tarjeta(tipo="aviso", tit="Ronda rápida: ¿qué verbo es?"); g.es("Ronda rápida. Te digo un pasado y tú me dices el verbo."); g.sil(0.8)
    for v in rnd.sample(vs, min(6, len(vs))): p_inverso(g, v)
    # Repaso de sesiones anteriores
    if previos:
        g.tarjeta(tipo="aviso", tit="Repaso de sesiones anteriores"); g.es("Repaso de lo que ya has aprendido."); g.sil(0.8)
        for k, v in enumerate(rnd.sample(previos, min(8, len(previos)))):
            [p_tres, p_frase_pasado, p_part, p_frase_perf][k % 4](g, v)
    # Historia
    g.tarjeta(tipo="aviso", tit="Una historia"); g.es("Para terminar, una pequeña historia. Primero, frase a frase."); g.sil(1.0)
    for en, es in s["historia"]:
        txt = en.replace("I read the news", "I red the news")
        g.tarjeta(tipo="historia", q=en, a=es)
        g.en2(txt, "-8%"); g.sil(0.9); g.es(es); g.sil(1.4)
    g.tarjeta(tipo="historia_entera", lineas=[en for en, _ in s["historia"]])
    g.es("Y ahora, entera, a velocidad normal."); g.sil(0.8)
    for en, _ in s["historia"]:
        g.en2(en.replace("I read the news", "I red the news")); g.sil(0.6)
    g.sil(1.0)
    if s["id"] < n_total:
        g.es(f"Fin de la sesión {s['id']}. Sigue andando, que empieza la siguiente."); g.sil(2.0)
    return vs

# ---------- audio ----------
def clip(voz, texto, rate):
    h = hashlib.sha1(f"{voz}|{rate}|{texto}".encode()).hexdigest()[:16]
    wav = os.path.join(CACHE, h + ".wav")
    if os.path.exists(wav): return wav
    mp3 = wav[:-4] + ".mp3"
    for intento in range(4):
        r = subprocess.run(["edge-tts", "--voice", voz, f"--rate={rate}", "--text", texto, "--write-media", mp3],
                           capture_output=True, text=True, timeout=60)
        if r.returncode == 0 and os.path.exists(mp3) and os.path.getsize(mp3) > 500: break
    else:
        raise SystemExit(f"edge-tts falló: {voz} {texto!r}\n{r.stderr[-400:]}")
    # a WAV mono 24 kHz, recortando silencio de los extremos
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp3, "-af",
        "silenceremove=start_periods=1:start_threshold=-50dB,areverse,silenceremove=start_periods=1:start_threshold=-50dB,areverse",
        "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16", wav], check=True)
    os.remove(mp3); return wav

def dur_wav(path): return (os.path.getsize(path) - 44) / (2 * SR)

def main():
    solo = int(sys.argv[sys.argv.index("--solo") + 1]) if "--solo" in sys.argv else None
    rnd = random.Random(2026)
    g = Guion()
    g.capitulo("Cómo funciona")
    g.tarjeta(tipo="titulo", tit="Verbos irregulares para pasear", sub="Cómo funciona")
    g.es("Hola, Adil. Esto no es una lista para escuchar: es un entrenamiento. "
         "Te voy a preguntar en español. Cuando oigas este sonido"); g.sil(0.3); g.tono(); g.sil(0.6)
    g.revela(); g.es("es tu turno: di la respuesta en voz alta, o en voz baja si hay gente. Luego te digo la buena. "
         "Lo importante es intentarlo antes de oírla, aunque falles: así es como se queda en la memoria. "
         "Los verbos van por familias que suenan parecido, y vuelven a salir cada poco, para que no se te olviden. "
         "Son cien verbos en nueve sesiones. Vamos allá."); g.sil(1.5)
    previos = []
    sesiones = [s for s in SESIONES if solo is None or s["id"] == solo]
    for s in sesiones:
        previos += sesion(g, s, previos, rnd, len(SESIONES))
    g.capitulo("Final")
    g.tarjeta(tipo="titulo", tit="¡Hecho!", sub="Cien verbos irregulares")
    g.es("Ya está. Has repasado los cien verbos irregulares. Mañana, cuando vuelvas a escucharlo, notarás que muchos ya te salen solos.")
    g.sil(1.0)

    # sintetizar en paralelo
    pedidos = sorted({(p[1], p[2], p[3]) for p in g.pasos if p[0] == "tts"})
    print(f"{len(pedidos)} frases distintas…", flush=True)
    with ThreadPoolExecutor(8) as ex:
        rutas = dict(zip(pedidos, ex.map(lambda a: clip(*a), pedidos)))
    tono = os.path.join(CACHE, "tono.wav")
    if not os.path.exists(tono):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
            "sine=frequency=880:duration=0.18", "-af", "volume=0.25,afade=t=in:d=0.02,afade=t=out:st=0.1:d=0.08",
            "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16", tono], check=True)
    # montar PCM crudo y calcular tiempos
    pcm = bytearray(); t = 0.0; tarjetas = []; caps = []
    for p in g.pasos:
        if p[0] == "tarjeta":
            tarjetas.append({"t": round(t, 2), **p[1]})
        elif p[0] == "revela":
            tarjetas[-1]["r"] = round(t, 2)
        elif p[0] == "cap":
            caps.append({"t": round(t, 2), "titulo": p[1]})
        elif p[0] == "sil":
            n = int(p[1] * SR); pcm += b"\0\0" * n; t += n / SR
        else:
            w = tono if p[0] == "tono" else rutas[(p[1], p[2], p[3])]
            with open(w, "rb") as f: d = f.read()[44:]
            pcm += d; t += len(d) / 2 / SR
            if p[0] == "tts": pcm += b"\0\0" * int(0.12 * SR); t += int(0.12 * SR) / SR
    nombre = "curso.mp3" if solo is None else f"prueba-{solo}.mp3"
    raw = os.path.join(CACHE, "todo.raw")
    open(raw, "wb").write(pcm)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", raw,
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", str(SR), "-c:a", "libmp3lame", "-b:a", "48k",
        os.path.join(SALIDA, nombre)], check=True)
    os.remove(raw)
    if solo is None:
        json.dump({"duracion": round(t, 1), "capitulos": caps, "tarjetas": tarjetas},
                  open(os.path.join(SALIDA, "guion.json"), "w"), ensure_ascii=False, indent=0)
    print(f"{nombre}: {t/60:.1f} min, {len(tarjetas)} tarjetas")
    for c in caps: print(f"  {c['t']/60:6.1f}  {c['titulo']}")

if __name__ == "__main__":
    main()
