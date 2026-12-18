#!/usr/bin/env python3
"""wave-digital-human video generation adapter.

Codex has no built-in image-to-video / talking-avatar model, so this script
bridges to an external video tool. Providers:

  fal      fal.ai talking-avatar models (image + audio -> lip-synced video).
           Default model: fal-ai/kling-video/ai-avatar/v2/standard
           Needs FAL_KEY env var. Paid per second of output; --yes required.
  command  Any local CLI / self-hosted tool via WAVE_VIDEO_CMD template with
           {image} {audio} {prompt} {duration} {output} placeholders.

Audio: pass --audio <file>, or --text "..." --tts edge to synthesize speech
with the edge-tts CLI first (pip install edge-tts).

Stdlib only. Python 3.9+.
"""
from __future__ import annotations
import argparse, json, mimetypes, os, shlex, shutil, subprocess, sys, time
import urllib.request, urllib.error
from pathlib import Path

DEFAULT_MODEL = "fal-ai/kling-video/ai-avatar/v2/standard"
ALT_MODELS = {
    "kling-avatar": "fal-ai/kling-video/ai-avatar/v2/standard",
    "kling-avatar-pro": "fal-ai/kling-video/ai-avatar/v2/pro",
    "veed-fabric": "veed/fabric-1.0",
    "sync-lipsync": "fal-ai/sync-lipsync/v3/image-to-video",
}

def fail(msg):
    print(f"error: {msg}", file=sys.stderr); return 1

def http_json(url, key=None, payload=None, method=None, timeout=60):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"))
    if key: req.add_header("Authorization", f"Key {key}")
    if data: req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:500]
        raise RuntimeError(f"HTTP {e.code} {url}: {body}")

def fal_upload(path: Path, key: str) -> str:
    """Upload a local file to fal storage, return its public file_url."""
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    init = http_json("https://rest.alpha.fal.ai/storage/upload/initiate?storage_type=fal-cdn-v3",
                     key=key, payload={"file_name": path.name, "content_type": ctype})
    upload_url, file_url = init.get("upload_url"), init.get("file_url")
    if not upload_url or not file_url:
        raise RuntimeError(f"fal upload initiate missing urls: {init}")
    req = urllib.request.Request(upload_url, data=path.read_bytes(), method="PUT")
    req.add_header("Content-Type", ctype)
    with urllib.request.urlopen(req, timeout=300) as r:
        if r.status >= 300: raise RuntimeError(f"fal upload PUT HTTP {r.status}")
    return file_url

def find_video_url(obj):
    if isinstance(obj, dict):
        v = obj.get("video")
        if isinstance(v, dict) and isinstance(v.get("url"), str): return v["url"]
        if isinstance(obj.get("video_url"), str): return obj["video_url"]
        for val in obj.values():
            u = find_video_url(val)
            if u: return u
    if isinstance(obj, list):
        for val in obj:
            u = find_video_url(val)
            if u: return u
    return None

def run_fal(args, image: Path, audio: Path) -> dict:
    key = os.environ.get("FAL_KEY", "").strip()
    if not key:
        raise RuntimeError("FAL_KEY not set. Get a key at https://fal.ai/dashboard/keys "
                           "then: export FAL_KEY=... (never paste it into chat/repo)")
    model = ALT_MODELS.get(args.model, args.model)
    print(f"uploading image+audio to fal storage, model={model}", file=sys.stderr)
    payload = {"image_url": fal_upload(image, key), "audio_url": fal_upload(audio, key)}
    if args.prompt: payload["prompt"] = args.prompt
    sub = http_json(f"https://queue.fal.run/{model}", key=key, payload=payload)
    status_url, response_url = sub.get("status_url"), sub.get("response_url")
    if not status_url or not response_url:
        raise RuntimeError(f"fal submit missing status/response url: {sub}")
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        st = http_json(status_url, key=key)
        status = st.get("status", "")
        print(f"fal status: {status}", file=sys.stderr)
        if status == "COMPLETED": break
        if status in ("FAILED", "ERROR"): raise RuntimeError(f"fal job failed: {st}")
        time.sleep(args.poll_sec)
    else:
        raise RuntimeError(f"fal job timed out after {args.timeout}s; request_id={sub.get('request_id')}")
    result = http_json(response_url, key=key)
    url = find_video_url(result)
    if not url: raise RuntimeError(f"no video url in fal result: {json.dumps(result)[:500]}")
    out = Path(args.output); out.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "wave-digital-human"})
    with urllib.request.urlopen(req, timeout=600) as r, open(out, "wb") as f:
        shutil.copyfileobj(r, f)
    return {"provider": "fal", "model": model, "request_id": sub.get("request_id"),
            "output": str(out), "bytes": out.stat().st_size}

def run_command(args, image: Path, audio: Path) -> dict:
    template = os.environ.get("WAVE_VIDEO_CMD", "").strip()
    if not template:
        raise RuntimeError('WAVE_VIDEO_CMD not set. Example: export WAVE_VIDEO_CMD='
                           '"my-video-cli --image {image} --audio {audio} --out {output}"')
    out = Path(args.output); out.parent.mkdir(parents=True, exist_ok=True)
    rendered = template.format(image=shlex.quote(str(image)), audio=shlex.quote(str(audio)),
                               prompt=shlex.quote(args.prompt or ""),
                               duration=args.duration, output=shlex.quote(str(out)))
    print(f"running: {rendered}", file=sys.stderr)
    p = subprocess.run(rendered, shell=True)
    if p.returncode != 0: raise RuntimeError(f"video command exited {p.returncode}")
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError(f"video command produced no output at {out}")
    return {"provider": "command", "output": str(out), "bytes": out.stat().st_size}

def synth_tts(args, workdir: Path) -> Path:
    if args.tts != "edge":
        raise RuntimeError("no --audio given; pass --audio <speech file> or --text with --tts edge")
    exe = shutil.which("edge-tts")
    if not exe:
        raise RuntimeError("edge-tts not found. Install: pip install edge-tts "
                           "(or record/provide --audio yourself)")
    audio = workdir / "speech.mp3"; workdir.mkdir(parents=True, exist_ok=True)
    cmd = [exe, "--voice", args.voice, "--text", args.text, "--write-media", str(audio)]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0: raise RuntimeError(f"edge-tts failed: {p.stderr[-500:]}")
    return audio

def cmd_check(_args):
    report = {
        "FAL_KEY_set": bool(os.environ.get("FAL_KEY", "").strip()),
        "WAVE_VIDEO_CMD_set": bool(os.environ.get("WAVE_VIDEO_CMD", "").strip()),
        "ffmpeg": shutil.which("ffmpeg"), "ffprobe": shutil.which("ffprobe"),
        "edge_tts": shutil.which("edge-tts"),
        "default_fal_model": DEFAULT_MODEL, "model_aliases": ALT_MODELS,
        "ready_fal": bool(os.environ.get("FAL_KEY", "").strip()),
        "ready_command": bool(os.environ.get("WAVE_VIDEO_CMD", "").strip()),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if (report["ready_fal"] or report["ready_command"]) else 1

def cmd_generate(args):
    image = Path(args.image)
    if not image.exists(): return fail(f"image not found: {image}")
    out = Path(args.output)
    try:
        audio = Path(args.audio) if args.audio else synth_tts(args, out.parent / "_tts")
        if not audio.exists(): return fail(f"audio not found: {audio}")
    except RuntimeError as e:
        return fail(str(e))
    plan = {"provider": args.provider, "model": ALT_MODELS.get(args.model, args.model),
            "image": str(image), "audio": str(audio), "output": args.output,
            "paid": args.provider == "fal"}
    if args.dry_run:
        print(json.dumps({"dry_run": True, **plan}, ensure_ascii=False, indent=2)); return 0
    if args.provider == "fal" and not args.yes:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return fail("fal generation is billed per second of output. "
                    "Re-run with --yes after the user confirms the spend.")
    try:
        result = run_fal(args, image, audio) if args.provider == "fal" else run_command(args, image, audio)
    except RuntimeError as e:
        return fail(str(e))
    print(json.dumps({"ok": True, **result}, ensure_ascii=False, indent=2))
    return 0

def main():
    ap = argparse.ArgumentParser(description="wave-digital-human video tool adapter (fal / command)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="report which video providers are configured").set_defaults(fn=cmd_check)
    g = sub.add_parser("generate", help="image + speech audio -> talking video")
    g.add_argument("--image", required=True, help="confirmed master frame image")
    g.add_argument("--audio", help="speech audio file (mp3/wav)")
    g.add_argument("--text", help="dialogue text, used with --tts edge when no --audio")
    g.add_argument("--tts", choices=["edge"], help="synthesize speech from --text")
    g.add_argument("--voice", default="zh-CN-XiaoxiaoNeural", help="edge-tts voice")
    g.add_argument("--prompt", default="Natural talking head, fixed camera, subtle head movement, "
                   "keep the same face, outfit and studio background, no subtitles, no watermark.")
    g.add_argument("--output", required=True)
    g.add_argument("--provider", choices=["fal", "command"], default="fal")
    g.add_argument("--model", default=DEFAULT_MODEL,
                   help="fal model id or alias: " + ", ".join(ALT_MODELS))
    g.add_argument("--duration", type=float, default=10, help="command provider only")
    g.add_argument("--timeout", type=int, default=1800)
    g.add_argument("--poll-sec", type=int, default=5)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--yes", action="store_true", help="confirm paid fal generation")
    g.set_defaults(fn=cmd_generate)
    a = ap.parse_args(); return a.fn(a)

if __name__ == "__main__":
    sys.exit(main())
