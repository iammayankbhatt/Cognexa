"""Make the narrated Cognexa demo video, end to end, from the local stack.

    uv run --project apps/api python demo/make_video.py
    uv run --project apps/api python demo/make_video.py --voice-dir demo/voice   # human narration

Steps: narration (Piper TTS, offline) -> demo data (demo/seed_demo.py --reset) -> recording
(demo/record.mjs, Playwright Chromium 1920x1080) -> assembly (ffmpeg) -> subtitles, frames and a
sync report. Everything in demo/output/ is regenerated on every run (and is gitignored).

Outputs: demo/output/cognexa_demo.mp4, cognexa_demo_silent.mp4, cognexa_demo.srt,
frames/scene_NN.png, sync_report.txt. Tools live in demo/.tools/ (gitignored): a separate uv
virtual environment with piper-tts (and imageio-ffmpeg when no system ffmpeg is installed) and
the downloaded Piper voice.

Local only: refuses to run when the API, database or Supabase are not on localhost. The demo
password is generated here, passed to the seed and the recorder through the environment, and never
printed or written to disk.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"
OUT = DEMO / "output"
WORK = OUT / "work"
TOOLS = DEMO / ".tools"
VENV = TOOLS / "venv"
VOICES = TOOLS / "voices"
VOICE = "en_US-lessac-medium"  # rhasspy/piper-voices, medium quality
API = os.environ.get("DEMO_API_URL", "http://localhost:8000")
WEB = os.environ.get("DEMO_WEB_URL", "http://localhost:3000")
QUESTION = "Why does my recursive function crash with a recursion depth error for big inputs?"
QUICK_CHECK_ANSWER = "Each call adds a stack frame until it returns."
LEAD_S = 0.4  # narration starts this long after its scene begins
TAIL_S = 1.0  # each scene holds at least narration + this
FADE_S = 0.25  # video fade out + fade in = 0.5 s between scenes
WARM_ROUTES = ["/", "/login", "/app", "/app/tutor", "/app/learn/recursion", "/app/graph",
               "/app/quizzes", "/admin/moderation", "/admin/proposals", "/how-it-works"]  # fmt: skip

sys.path.insert(0, str(ROOT / "apps" / "api"))
sys.path.insert(0, str(DEMO))


def say(msg: str) -> None:
    print(f"[make_video] {msg}", flush=True)


def run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=True, text=True, encoding="utf-8", errors="replace", **kw)


# ------------------------------------------------------------------ tools
def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_tools_venv() -> None:
    if venv_python().exists():
        return
    say("creating the demo tools environment (uv venv + piper-tts + imageio-ffmpeg)")
    run(["uv", "venv", str(VENV), "--python", "3.12", "-q"])
    run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(venv_python()),
            "-q",
            "piper-tts",
            "imageio-ffmpeg",
        ]
    )


def find_ffmpeg() -> tuple[str, str]:
    """(path, source). System ffmpeg first, then the static build from imageio-ffmpeg."""
    system = shutil.which("ffmpeg")
    if system:
        return system, "system"
    ensure_tools_venv()
    out = run([str(venv_python()), "-c", "import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())"],
              capture_output=True).stdout.strip()  # fmt: skip
    return out, "imageio-ffmpeg"


def media_seconds(ffmpeg: str, path: Path) -> float:
    """Duration from ffmpeg's own header read (no ffprobe needed)."""
    p = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")  # fmt: skip
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", p.stderr)
    if not m or "N/A" in p.stderr.split("Duration:")[1][:12]:
        # webm without a duration header: decode to null and read the last time stamp
        p = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path), "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")  # fmt: skip
        times = re.findall(r"time=(\d+):(\d+):(\d+\.\d+)", p.stderr)
        if not times:
            raise RuntimeError(f"cannot read the duration of {path}")
        h, mi, s = times[-1]
        return int(h) * 3600 + int(mi) * 60 + float(s)
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / float(w.getframerate())


# ------------------------------------------------------------------ narration
@dataclass
class Scene:
    n: int
    title: str
    text: str
    wav: Path | None = None
    seconds: float = 0.0


def parse_narration(live: bool) -> list[Scene]:
    scenes: list[Scene] = []
    cur: Scene | None = None
    for line in (DEMO / "narration.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## (\d+) · (.+)$", line.strip())
        if m:
            cur = Scene(int(m.group(1)), m.group(2).strip(), "")
            scenes.append(cur)
            continue
        s = line.strip()
        if cur is None or not s or s.startswith("_"):
            continue
        if s.startswith("Offline:"):
            if live:
                continue
            s = s[len("Offline:") :].strip()
        elif s.startswith("Live:"):
            if not live:
                continue
            s = s[len("Live:") :].strip()
        cur.text = f"{cur.text} {s}".strip()
    return scenes


def tts_piper(text: str, out: Path) -> None:
    ensure_tools_venv()
    model = VOICES / f"{VOICE}.onnx"
    if not model.exists():
        say(f"downloading the Piper voice {VOICE} (rhasspy/piper-voices)")
        VOICES.mkdir(parents=True, exist_ok=True)
        run(
            [
                str(venv_python()),
                "-m",
                "piper_tts.download_voices",
                "--download-dir",
                str(VOICES),
                VOICE,
            ]
        )
    run([str(venv_python()), "-m", "piper_tts", "-m", str(model), "-f", str(out),
         "--length-scale", "1.3", "--sentence-silence", "0.5"],
        input=text, capture_output=True)  # fmt: skip


def tts_windows(text: str, out: Path) -> None:
    """Fallback: Windows' built-in speech (System.Speech)."""
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate = -1; "
        f"$s.SetOutputToWaveFile('{out}'); $s.Speak([Console]::In.ReadToEnd()); $s.Dispose()"
    )
    run(["powershell", "-NoProfile", "-Command", script], input=text, capture_output=True)


def make_narration(scenes: list[Scene], voice_dir: Path | None, ffmpeg: str) -> str:
    audio = WORK / "audio"
    audio.mkdir(parents=True, exist_ok=True)
    engine = "human recording" if voice_dir else f"Piper TTS ({VOICE})"
    for sc in scenes:
        target = audio / f"{sc.n:02d}.wav"
        if voice_dir:
            src = next((p for p in voice_dir.glob(f"{sc.n:02d}.*")), None)
            if src is None:
                raise SystemExit(f"--voice-dir: no recording for scene {sc.n} ({sc.n:02d}.wav)")
            run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
                 "-ac", "1", "-ar", "48000", str(target)])  # fmt: skip
        else:
            try:
                tts_piper(sc.text, target)
            except Exception as e:  # noqa: BLE001 - fall back to the OS voice, and say so
                if os.name != "nt":
                    raise
                say(f"Piper failed ({e}); using Windows' built-in speech instead")
                engine = "Windows System.Speech (fallback)"
                tts_windows(sc.text, target)
        sc.wav = target
        sc.seconds = wav_seconds(target)
        say(f"  narration {sc.n:02d} {sc.title}: {sc.seconds:.1f} s, {len(sc.text.split())} words")
    return engine


# ------------------------------------------------------------------ mode + services
def detect_mode() -> dict[str, Any]:
    """Live AI only when a real provider is configured AND its key is set (scripts/check_env.py
    reports SET / MISSING / PLACEHOLDER; values are never printed)."""
    from app.core.config import get_settings

    s = get_settings()
    report = run(
        [sys.executable, str(ROOT / "scripts" / "check_env.py")], capture_output=True, cwd=ROOT
    ).stdout
    status = {
        m.group(1): m.group(2)
        for m in re.finditer(r"^(\w+)\s+\S+\s+\d+\s+(SET|MISSING|PLACEHOLDER)", report, re.M)
    }
    provider = (s.llm_primary_provider or "fake").lower()
    key_var = {"groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY"}.get(provider)
    live = provider != "fake" and key_var is not None and status.get(key_var) == "SET"
    label = f"Live AI: {provider.capitalize()}" if live else "Offline demo mode: mock AI answers"
    return {"live": live, "label": label}


def api_is_cognexa() -> bool | None:
    """True: Cognexa's API; False: something else answers; None: nothing answers."""
    try:
        r = httpx.get(f"{API}/health", timeout=5)
    except httpx.HTTPError:
        return None
    return r.status_code == 200 and r.json() == {"status": "ok"}


def web_up() -> bool:
    try:
        return httpx.get(WEB, timeout=10).status_code == 200
    except httpx.HTTPError:
        return False


def wait_for(check: Any, what: str, seconds: int = 180) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return
        time.sleep(2)
    raise SystemExit(f"{what} did not come up within {seconds} s")


def ensure_services() -> list[subprocess.Popen[bytes]]:
    started: list[subprocess.Popen[bytes]] = []
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    state = api_is_cognexa()
    if state is False:
        raise SystemExit(
            f"{API} is answered by another app (not Cognexa's API); free the port first."
        )
    if state is None:
        say("starting the API (uvicorn :8000)")
        started.append(subprocess.Popen(["uv", "run", "uvicorn", "app.main:app", "--port", "8000"],
                                        cwd=ROOT / "apps" / "api", stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, creationflags=flags))  # fmt: skip
        wait_for(lambda: api_is_cognexa() is True, "the API")
    if not web_up():
        say("starting the web app (next dev :3000)")
        npm = "npm.cmd" if os.name == "nt" else "npm"
        started.append(subprocess.Popen([npm, "run", "dev"], cwd=ROOT / "apps" / "web",
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        creationflags=flags))  # fmt: skip
        wait_for(web_up, "the web app")
    deep = httpx.get(f"{API}/health/deep", timeout=20).json()
    if deep.get("status") != "ok":
        raise SystemExit(f"/health/deep is not ok: {deep}")
    return started


def stop(procs: list[subprocess.Popen[bytes]]) -> None:
    for p in procs:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
        else:
            p.terminate()


def warm_up() -> None:
    """The dev server compiles each route on first request; do it before the camera rolls."""
    with httpx.Client(timeout=120, follow_redirects=True) as c:
        for r in WARM_ROUTES:
            try:
                c.get(WEB + r)
            except httpx.HTTPError:
                pass


# ------------------------------------------------------------------ cards
CARD_CSS = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
  html,body{margin:0;height:100%;background:#07060B;color:#ECEAF5;font-family:Inter,"Segoe UI",system-ui,sans-serif}
  body{display:flex;align-items:center;justify-content:center;overflow:hidden;
    background:radial-gradient(1200px 600px at 20% 10%,rgba(124,58,237,.28),transparent 60%),
               radial-gradient(900px 500px at 85% 90%,rgba(34,211,238,.16),transparent 60%),#07060B}
  .wrap{max-width:1500px;padding:0 80px}
  .eyebrow{color:#22D3EE;letter-spacing:.22em;text-transform:uppercase;font-weight:600;font-size:22px}
  h1{font-size:76px;line-height:1.08;margin:22px 0 26px;font-weight:700;letter-spacing:-.02em}
  h1 span{background:linear-gradient(90deg,#A78BFA,#22D3EE);-webkit-background-clip:text;background-clip:text;color:transparent}
  .sub{font-size:30px;color:#C9C6D9;margin:0 0 12px}
  .meta{font-size:24px;color:#9C98B0;margin-top:36px;line-height:1.6}
  .bar{width:180px;height:6px;border-radius:6px;background:linear-gradient(90deg,#7C3AED,#22D3EE);margin-top:40px}
  .cols{display:grid;grid-template-columns:1fr 1fr;gap:40px;margin-top:40px}
  .col{background:#17142A;border:1px solid #332C4D;border-radius:22px;padding:36px 40px}
  .col h2{margin:0 0 18px;font-size:34px}
  .col.two{border-color:#7C3AED;box-shadow:0 0 40px rgba(124,58,237,.25)}
  .col h2 small{display:block;color:#22D3EE;font-size:18px;letter-spacing:.18em;text-transform:uppercase;margin-bottom:8px}
  ul{margin:0;padding-left:26px;font-size:25px;line-height:1.65;color:#ECEAF5}
  li::marker{color:#22D3EE}
</style>"""


def write_cards() -> tuple[Path, Path]:
    title = WORK / "title.html"
    title.write_text(
        f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Cognexa</title>{CARD_CSS}</head>
<body><div class="wrap">
  <div class="eyebrow">B.Tech project · Demo</div>
  <h1><span>Cognexa</span>: a knowledge-graph-grounded<br>AI tutor for DSA</h1>
  <p class="sub">Towards Agentic GraphRAG · Team CSE27-125 · Graphic Era Hill University</p>
  <p class="meta">Ansh Karki · Mayank Bhatt · Divyanshi Kaushik · Harshita Pant<br>
  Guide: Mr. Akash Chauhan, Assistant Professor</p>
  <div class="bar"></div>
</div></body></html>""",
        encoding="utf-8",
    )
    closing = WORK / "closing.html"
    closing.write_text(
        f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Cognexa</title>{CARD_CSS}</head>
<body><div class="wrap">
  <div class="eyebrow">Where the project stands</div>
  <div class="cols">
    <div class="col"><h2><small>Phase I · delivered</small>Working prototype</h2><ul>
      <li>Pre-seeded DSA dataset: concept graph, notes, questions</li>
      <li>GraphRAG tutor with an explainable trace</li>
      <li>Quizzes, mastery model, rule-based recommender</li>
      <li>Admin review of content and LLM proposals</li>
      <li>Automated tests passing</li></ul></div>
    <div class="col two"><h2><small>Phase II · next</small>From prototype to study</h2><ul>
      <li>Live AI providers (real model answers)</li>
      <li>Deployment on free cloud tiers</li>
      <li>Real-model evaluation of GraphRAG vs plain RAG</li>
      <li>User study with matched pre- and post-tests</li></ul></div>
  </div>
  <p class="meta">Cognexa · Team CSE27-125 · Graphic Era Hill University</p>
</div></body></html>""",
        encoding="utf-8",
    )
    return title, closing


def answer_key() -> dict[str, Any]:
    from seed_demo import load_keys

    return {
        qid: {
            "type": q["type"],
            "answer": q.get("answer"),
            "options": [o["id"] for o in q.get("options") or []],
        }
        for qid, q in load_keys().items()
        if qid.startswith("recursion-")
    }


# ------------------------------------------------------------------ assembly
def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def cues(text: str) -> list[str]:
    """Sentences, long ones split at commas, each at most about 84 characters (two lines)."""
    parts: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", text.strip()):
        while len(sent) > 84:
            cut = sent.rfind(", ", 0, 84)
            cut = cut + 1 if cut > 20 else sent.rfind(" ", 0, 84)
            parts.append(sent[:cut].strip())
            sent = sent[cut:].strip()
        if sent:
            parts.append(sent)
    return parts


def wrap2(s: str, width: int = 42) -> str:
    if len(s) <= width:
        return s
    cut = s.rfind(" ", 0, len(s) // 2 + 6)
    return s[:cut] + "\n" + s[cut + 1 :]


def find_flash(ffmpeg: str, raw: Path, start: float, length: float) -> float | None:
    """Video time of the first magenta sync frame in [start, start + length] (50 fps scan)."""
    fps, size = 50, 8
    p = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, start):.3f}",
                        "-t", f"{length:.3f}", "-i", str(raw), "-vf", f"fps={fps},scale={size}:{size}",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)  # fmt: skip
    frame = size * size * 3
    data = p.stdout
    for i in range(len(data) // frame):
        px = data[i * frame : (i + 1) * frame]
        c = (size * (size // 2) + size // 2) * 3
        r, g, b = px[c], px[c + 1], px[c + 2]
        if r > 200 and g < 80 and b > 200:
            return max(0.0, start) + i / fps
    return None


def clock_map(
    ffmpeg: str, raw: Path, timings: dict[str, Any], video_len: float
) -> tuple[float, float, str]:
    """(a, b) so that video_time = a + b * recorder_time, from the two sync flashes."""
    marks = timings.get("syncMarks") or []
    if len(marks) >= 2:
        v1 = find_flash(ffmpeg, raw, marks[0] - 4.0, 12.0)
        v2 = find_flash(ffmpeg, raw, video_len - 14.0, 14.0)
        if v1 is not None and v2 is not None and v2 > v1:
            b = (v2 - v1) / (marks[-1] - marks[0])
            a = v1 - b * marks[0]
            how = f"sync flashes at video {v1:.2f}s / {v2:.2f}s (recorder {marks[0]:.2f}s / {marks[-1]:.2f}s)"
            if len(marks) == 3:  # the middle flash checks the mapping
                guess = a + b * marks[1]
                vm = find_flash(ffmpeg, raw, guess - 3.0, 6.0)
                how += (
                    f"; middle flash predicted {guess:.2f}s, found {vm:.2f}s (error {1000 * (vm - guess):+.0f} ms)"
                    if vm is not None
                    else "; middle flash NOT found"
                )
            return a, b, how
    return video_len - timings["recordedSeconds"], 1.0, "end alignment (sync flashes not found)"


def assemble(
    ffmpeg: str, scenes: list[Scene], timings: dict[str, Any], raw: Path
) -> dict[str, Any]:
    by_n = {s.n: s for s in scenes}
    ok = [t for t in timings["scenes"] if t["status"] == "ok"]
    video_len = media_seconds(ffmpeg, raw)
    a0, scale, how = clock_map(ffmpeg, raw, timings, video_len)
    offset = a0
    say(
        f"raw video {video_len:.2f} s; clock map: video = {a0:+.3f} + {scale:.5f} x recorder ({how})"
    )

    vf, labels, cursor, placed = [], [], 0.0, []
    for i, t in enumerate(ok):
        a = max(0.0, a0 + scale * t["start"])
        b = min(video_len, a0 + scale * t["end"])
        d = b - a
        vf.append(
            f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS,fps=30,"
            f"scale=1920:1080:flags=lanczos,format=yuv420p,"
            f"fade=t=in:st=0:d={FADE_S},fade=t=out:st={max(0.0, d - FADE_S):.3f}:d={FADE_S}[v{i}]"
        )
        labels.append(f"[v{i}]")
        placed.append({"n": t["n"], "title": t["title"], "raw_start": a, "raw_end": b,
                       "final_start": cursor, "duration": d})  # fmt: skip
        cursor += d
    total = cursor
    vf.append(f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0[vout]")
    (WORK / "video_filter.txt").write_text(";\n".join(vf), encoding="utf-8")
    silent = OUT / "cognexa_demo_silent.mp4"
    run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw),
         "-/filter_complex", str(WORK / "video_filter.txt"), "-map", "[vout]",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", "-an", str(silent)])  # fmt: skip

    # narration: each scene's WAV at its scene's start (+ lead), mixed, loudness-normalised
    inputs, af, mix = [], [], []
    for i, p in enumerate(placed):
        sc = by_n[p["n"]]
        at = p["final_start"] + LEAD_S
        p["audio_start"], p["audio_end"] = at, at + sc.seconds
        ms = int(round(at * 1000))
        inputs += ["-i", str(sc.wav)]
        af.append(
            f"[{i}:a]aresample=48000,aformat=channel_layouts=mono,afade=t=in:st=0:d=0.05,"
            f"afade=t=out:st={max(0.0, sc.seconds - 0.25):.3f}:d=0.25,adelay={ms}|{ms}[a{i}]"
        )
        mix.append(f"[a{i}]")
    af.append(
        f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0:dropout_transition=0,"
        f"loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,apad,atrim=0:{total:.3f}[aout]"
    )
    (WORK / "audio_filter.txt").write_text(";\n".join(af), encoding="utf-8")
    voice = WORK / "narration.m4a"
    run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *inputs,
         "-/filter_complex", str(WORK / "audio_filter.txt"), "-map", "[aout]",
         "-c:a", "aac", "-b:a", "192k", "-ac", "2", str(voice)])  # fmt: skip
    final = OUT / "cognexa_demo.mp4"
    run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(silent), "-i", str(voice),
         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "copy", "-shortest",
         "-movflags", "+faststart", str(final)])  # fmt: skip

    # subtitles from the same timings
    lines, k = [], 1
    for p in placed:
        sc = by_n[p["n"]]
        parts = cues(sc.text)
        chars = sum(len(c) for c in parts) or 1
        t = p["audio_start"]
        for c in parts:
            d = sc.seconds * len(c) / chars
            lines.append(f"{k}\n{srt_time(t)} --> {srt_time(t + d - 0.05)}\n{wrap2(c)}\n")
            k += 1
            t += d
    (OUT / "cognexa_demo.srt").write_text("\n".join(lines), encoding="utf-8")

    # one frame per scene (two thirds in, after the highlights have appeared)
    frames = OUT / "frames"
    frames.mkdir(exist_ok=True)
    for p in placed:
        at = p["final_start"] + p["duration"] * 0.66
        run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", str(final),
             "-frames:v", "1", str(frames / f"scene_{p['n']:02d}.png")])  # fmt: skip
    return {"total": total, "placed": placed, "offset": offset, "scale": scale, "how": how, "final": final,
            "final_seconds": media_seconds(ffmpeg, final)}  # fmt: skip


def sync_report(result: dict[str, Any], timings: dict[str, Any], scenes: list[Scene]) -> list[str]:
    rows = [
        "scene  title                         video start  audio start  narration  scene len  audio ends before cut"
    ]
    problems = []
    for p in result["placed"]:
        sc = next(s for s in scenes if s.n == p["n"])
        margin = (p["final_start"] + p["duration"]) - p["audio_end"]
        okay = margin >= 0.3 and abs(p["audio_start"] - p["final_start"] - LEAD_S) < 0.01
        if not okay:
            problems.append(p["n"])
        rows.append(
            f"{p['n']:>5}  {p['title'][:28]:<28}  {p['final_start']:>10.2f}s  {p['audio_start']:>10.2f}s  "
            f"{sc.seconds:>8.2f}s  {p['duration']:>8.2f}s  {'yes' if okay else 'NO'} ({margin:+.2f}s)"
        )
    skipped = [t for t in timings["scenes"] if t["status"] != "ok"]
    rows.append("")
    rows.append(
        f"recorder-to-video clock: video = {result['offset']:+.3f} s + {result['scale']:.5f} x recorder time; {result['how']}"
    )
    drift_ms = abs(result["scale"] - 1.0) * timings["recordedSeconds"] * 1000
    rows.append(f"clock drift over the recording: {drift_ms:.0f} ms (corrected)")
    rows.append(f"final length: {result['final_seconds']:.2f} s (timeline {result['total']:.2f} s)")
    for t in skipped:
        rows.append(f"SKIPPED scene {t['n']} {t['title']}: {t['error']}")
    if problems:
        rows.append(f"SYNC PROBLEMS in scenes {problems}")
    (OUT / "sync_report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return rows


# ------------------------------------------------------------------ main
def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--voice-dir", type=Path, help="use your own recordings 01.wav … 12.wav instead of TTS"
    )
    ap.add_argument(
        "--assemble-only",
        action="store_true",
        help="re-run only the ffmpeg assembly from the last recording in demo/output/work",
    )
    args = ap.parse_args()
    if args.assemble_only:
        ffmpeg, _ = find_ffmpeg()
        summary = (
            json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
            if (OUT / "summary.json").exists()
            else {}
        )
        plan = json.loads((WORK / "plan.json").read_text(encoding="utf-8"))
        scenes = parse_narration(plan["mode"]["live"])
        for sc in scenes:
            sc.wav = WORK / "audio" / f"{sc.n:02d}.wav"
            sc.seconds = wav_seconds(sc.wav)
        finish(
            ffmpeg,
            scenes,
            plan["mode"],
            summary.get("voice", f"Piper TTS ({VOICE})"),
            summary.get("ffmpeg", "?"),
        )
        return

    from seed_demo import check_local

    check_local(API)
    ffmpeg, ff_source = find_ffmpeg()
    say(f"ffmpeg: {ff_source}")
    mode = detect_mode()
    say(f"mode: {mode['label']}")

    if OUT.exists():
        shutil.rmtree(OUT)
    WORK.mkdir(parents=True)

    scenes = parse_narration(mode["live"])
    engine = make_narration(scenes, args.voice_dir, ffmpeg)

    procs = ensure_services()
    try:
        password = secrets.token_urlsafe(18)
        env = {**os.environ, "DEMO_PASSWORD": password}
        say("seeding the demo data (local stack, --reset)")
        run(
            [sys.executable, str(DEMO / "seed_demo.py"), "--reset", "--api", API], env=env, cwd=ROOT
        )
        say("warming up the web routes")
        warm_up()
        title, closing = write_cards()
        plan = {
            "baseURL": WEB,
            "outDir": str(WORK),
            "mode": mode,
            "titleCard": str(title),
            "closingCard": str(closing),
            "question": QUESTION,
            "quickCheckAnswer": QUICK_CHECK_ANSWER,
            "reportComment": __import__("seed_demo").REPORT_COMMENT,
            "accounts": {
                "student": {"email": "riya.demo@example.com"},
                "admin": {"email": "admin.demo@example.com"},
            },
            "answerKey": answer_key(),
            "wrongAnswers": 2,
            "tailPause": 0.0,
            "midSyncAfter": 6,
            "scenes": [
                {"n": s.n, "title": s.title, "duration": round(LEAD_S + s.seconds + TAIL_S, 2)}
                for s in scenes
            ],
        }
        (WORK / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
        say("recording (Playwright, Chromium 1920x1080)")
        run(["node", str(DEMO / "record.mjs"), str(WORK / "plan.json")], env=env, cwd=ROOT)
    finally:
        stop(procs)

    finish(ffmpeg, scenes, mode, engine, ff_source)


def finish(
    ffmpeg: str, scenes: list[Scene], mode: dict[str, Any], engine: str, ff_source: str
) -> None:
    timings = json.loads((WORK / "timings.json").read_text(encoding="utf-8"))
    say("assembling (ffmpeg)")
    result = assemble(ffmpeg, scenes, timings, WORK / "raw.webm")
    rows = sync_report(result, timings, scenes)
    print("\n".join(rows))
    included = [t["n"] for t in timings["scenes"] if t["status"] == "ok"]
    skipped = [t["n"] for t in timings["scenes"] if t["status"] != "ok"]
    summary = {
        "video": str(result["final"].relative_to(ROOT)),
        "seconds": round(result["final_seconds"], 2),
        "scenes_included": included,
        "scenes_skipped": skipped,
        "voice": engine,
        "mode": mode["label"],
        "ffmpeg": ff_source,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    say(json.dumps(summary))


if __name__ == "__main__":
    main()
