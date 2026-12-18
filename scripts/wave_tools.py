#!/usr/bin/env python3
"""wave-digital-human tools: storyboard check, clip inspect, seam check, concat.
Zero third-party deps; needs ffmpeg/ffprobe. Python 3.9+."""
from __future__ import annotations
import argparse, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path

def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"command failed {p.returncode}: {' '.join(map(str,cmd))}\n{p.stderr[-2000:]}")
    return p

def ff():
    a, b = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not a or not b: raise RuntimeError("ffmpeg/ffprobe not in PATH")
    return a, b

def probe(path):
    _, fp = ff()
    d = json.loads(run([fp,"-v","error","-show_streams","-show_format","-of","json",str(path)]).stdout)
    v = next((s for s in d["streams"] if s["codec_type"]=="video"), {})
    a = next((s for s in d["streams"] if s["codec_type"]=="audio"), None)
    num, _, den = (v.get("avg_frame_rate") or "24/1").partition("/")
    fps = float(num)/float(den or 1) if float(den or 1) else 24.0
    return {"duration_sec": round(float(d["format"].get("duration",0)),3),
            "width": v.get("width"), "height": v.get("height"), "fps": round(fps,3),
            "video_codec": v.get("codec_name"), "has_audio": a is not None,
            "audio_codec": a.get("codec_name") if a else None,
            "sample_rate": int(a["sample_rate"]) if a and a.get("sample_rate") else None}

def norm(t): return "".join(c for c in t if c.isalnum())

def cmd_validate(args):
    board = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
    errors = []
    if board.get("mode","wave-video") not in ("wave-video","muse-video"):
        errors.append(f"unknown mode: {board.get('mode')}")
    shots = board.get("shots") or []
    if not shots: errors.append("shots is empty")
    for i,s in enumerate(shots,1):
        if not str(s.get("dialogue","")).strip(): errors.append(f"shot {i}: empty dialogue")
        d = s.get("duration_sec")
        if not isinstance(d,(int,float)) or not (4 <= d <= 30):
            errors.append(f"shot {i}: duration_sec={d} not in 4-30")
    if args.script_file:
        script = Path(args.script_file).read_text(encoding="utf-8")
        joined = "".join(str(s.get("dialogue","")) for s in shots)
        if norm(script) != norm(joined):
            errors.append("dialogue does not match script verbatim (normalized)")
    out = {"ok": not errors, "errors": errors, "shots": len(shots),
           "total_duration_sec": sum(float(s.get("duration_sec",0)) for s in shots)}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1

def trailing_silence(path, dur):
    f,_ = ff()
    p = subprocess.run([f,"-i",str(path),"-af","silencedetect=noise=-45dB:d=0.08","-f","null","-"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    starts = [float(x) for x in re.findall(r"silence_start:\s*([\d.]+)", p.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", p.stderr)]
    # Trailing silence: last silence runs to (or past, AAC priming) end of file.
    if starts and (not ends or ends[-1] >= dur - 0.05):
        return round(max(0.0, dur - starts[-1]),3)
    return 0.0

def cmd_inspect(args):
    info = probe(args.clip)
    info["trailing_silence_sec"] = trailing_silence(args.clip, info["duration_sec"]) if info["has_audio"] else None
    info["ok"] = bool(info["width"] and info["has_audio"])
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0 if info["ok"] else 1

def frame_ppm(video, at, out, w=160):
    f,_ = ff()
    run([f,"-y","-ss",str(at),"-i",str(video),"-frames:v","1","-vf",f"scale={w}:-2",str(out)])

def read_ppm(path):
    data = Path(path).read_bytes(); parts = data.split(None,4)
    # P6 <w> <h> <max> <pixels>
    assert parts[0]==b"P6", "not ppm"
    return int(parts[1]), int(parts[2]), parts[4]

def cmd_seam(args):
    f,_ = ff(); ia, ib = probe(args.a), probe(args.b)
    with tempfile.TemporaryDirectory(prefix="wave_seam_") as td:
        pa, pb = Path(td)/"a.ppm", Path(td)/"b.ppm"
        frame_ppm(args.a, max(0,ia["duration_sec"]-0.05), pa)
        frame_ppm(args.b, 0.05, pb)
        wa,ha,xa = read_ppm(pa); wb,hb,xb = read_ppm(pb)
        n = min(len(xa),len(xb)); mae = sum(abs(xa[i]-xb[i]) for i in range(n))/n if n else 255
        if args.out_image:
            Path(args.out_image).parent.mkdir(parents=True, exist_ok=True)
            run([f,"-y","-ss",str(max(0,ia["duration_sec"]-0.05)),"-i",str(args.a),
                 "-ss","0.05","-i",str(args.b),"-filter_complex","[0:v][1:v]hstack=inputs=2",
                 "-frames:v","1",str(args.out_image)])
    verdict = "smooth" if mae<12 else "minor_color_shift" if mae<30 else "jump_detected"
    print(json.dumps({"rgb_mae":round(mae,2),"verdict":verdict,
                      "out_image":args.out_image},ensure_ascii=False,indent=2)); return 0

def cmd_concat(args):
    f,_ = ff(); infos = [probe(c) for c in args.clips]
    first = infos[0]; w,h = first["width"], first["height"]
    fps = int(round(first["fps"])) or 24
    fade = max(0, args.audio_fade_ms) / 1000.0
    inputs, filt = [], []
    for i,(c,info) in enumerate(zip(args.clips, infos)):
        inputs += ["-i",str(c)]
        trim = args.trim_seam_still if i > 0 else 0.0
        dur = max(0.1, info["duration_sec"] - trim)
        vtrim = f"trim=start={trim},setpts=PTS-STARTPTS," if trim else ""
        filt.append(f"[{i}:v]{vtrim}scale={w}:{h},fps={fps},setsar=1[v{i}]")
        if info["has_audio"]:
            atrim = f"atrim=start={trim},asetpts=PTS-STARTPTS," if trim else ""
            afade = (f",afade=t=in:st=0:d={fade},afade=t=out:st={max(0.0,dur-fade):.3f}:d={fade}"
                     if fade and len(args.clips) > 1 else "")
            filt.append(f"[{i}:a]{atrim}aresample=48000{afade}[a{i}]")
        else:
            # No audio track: synthesize silence so concat does not fail.
            filt.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[a{i}]")
    labels = "".join(f"[v{i}][a{i}]" for i in range(len(args.clips)))
    filt.append(f"{labels}concat=n={len(args.clips)}:v=1:a=1[v][a]")
    out = Path(args.output); out.parent.mkdir(parents=True, exist_ok=True)
    run([f,"-y",*inputs,"-filter_complex",";".join(filt),"-map","[v]","-map","[a]",
         "-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac","-ar","48000",str(out)])
    backup = out.with_name("final-original.mp4")
    if out.name=="final.mp4" and not backup.exists(): shutil.copyfile(out,backup)
    print(json.dumps({"ok":True,"output":str(out),**probe(out)},ensure_ascii=False,indent=2)); return 0

def main():
    ap = argparse.ArgumentParser(description="wave-digital-human validate/inspect/seam/concat tools")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p=sub.add_parser("validate-storyboard"); p.add_argument("storyboard"); p.add_argument("--script-file"); p.set_defaults(fn=cmd_validate)
    p=sub.add_parser("inspect-clip"); p.add_argument("clip"); p.set_defaults(fn=cmd_inspect)
    p=sub.add_parser("check-seam"); p.add_argument("a"); p.add_argument("b"); p.add_argument("--out-image"); p.set_defaults(fn=cmd_seam)
    p=sub.add_parser("concat"); p.add_argument("output"); p.add_argument("clips",nargs="+")
    p.add_argument("--trim-seam-still",type=float,default=0.0); p.add_argument("--audio-fade-ms",type=int,default=15)
    p.set_defaults(fn=cmd_concat)
    a=ap.parse_args(); return a.fn(a)

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as e: print(f"error: {e}",file=sys.stderr); sys.exit(1)
