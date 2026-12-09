"""Rebuild the fire-cue listening excerpts and the source/mix comparison from the recorded Y3 run."""

import collections
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import wave

import numpy as np

OUT = Path(__file__).resolve().parent
AUDIT = OUT.parent
PROJECT = OUT.parents[2]
TOOLS = PROJECT / "playtest_assets"
sys.path.insert(0, str(TOOLS))
from verify_art_audio import RATE, best_peak, pcm, templates


def raw_pcm(path, rate=RATE):
    decode = ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(rate),
              "-f", "f32le", "pipe:1"]
    return np.frombuffer(subprocess.check_output(decode), dtype="<f4").astype(np.float64)


def db_rms(x):
    return 10 * np.log10(np.mean(x * x))


def narrow_match(track, start, template):
    # Once the onset is known, only permit +/-12 ms of local mismatch.
    radius = round(.012 * RATE)
    center = round(start * RATE)
    ref = template - template.mean()
    part = track[center - radius:center + radius + len(ref)]
    if len(part) != len(ref) + 2 * radius:
        return 0.
    sums = np.r_[0., np.cumsum(part)]
    sq = np.r_[0., np.cumsum(part * part)]
    n = len(ref)
    norm = np.sqrt(np.maximum(sq[n:] - sq[:-n] - (sums[n:] - sums[:-n]) ** 2 / n, 1e-15))
    return float(np.max(np.abs(np.correlate(part, ref, "valid")) / (norm * np.linalg.norm(ref))))


def main():
    prior = json.loads((AUDIT / "进程录音与原声波形对时复核.json").read_bytes())
    run = PROJECT / "maps/EntryMap/script/.log" / prior["实机编号"]
    recording = run / "media/audio.wav"
    digest = hashlib.sha256(recording.read_bytes()).hexdigest()
    assert digest.lower() == prior["WAV_SHA256"].lower()
    sync = json.loads((AUDIT / "实机录像采样.json").read_bytes())
    keys = ("mark_cast", "mark_fire")
    reader = prior["逐类结果"]
    paths = {k: TOOLS / reader[k]["原音"] for k in keys}
    originals = {k: raw_pcm(p) for k, p in paths.items()}
    a, b = (originals[k] for k in keys)
    windows = []
    for lo, hi in [(0, .16), (.16, .4), (.4, .8), (.8, 1.25)]:
        s = slice(round(lo * RATE), round(hi * RATE))
        windows.append({"seconds": [lo, hi], "pearson_zero_lag": round(float(np.corrcoef(a[s], b[s])[0, 1]), 5),
                        "fire_minus_cast_db_rms": round(float(db_rms(b[s]) - db_rms(a[s])), 3)})

    refs = templates()
    track, raw = pcm(recording), raw_pcm(recording)
    tests = []
    for truth in keys:
        for sample in reader[truth]["样本"]:
            t = sample["音频秒"]
            early = {k: best_peak(track, t, refs[reader[k]["声音对象"]][2]) for k in keys}
            best, lag, backup = max(early.values(), key=lambda match: match[0])
            onset = t + lag
            tail = {k: narrow_match(raw, onset + .8, originals[k][round(.8*RATE):round(1.25*RATE)])
                    for k in keys}
            winner, other = sorted(keys, key=tail.get, reverse=True)
            confident = best >= .46 and best - backup > .075 and tail[winner] >= .46 and tail[winner] - tail[other] > .075
            tests.append(dict(log_cue=truth, token=sample["事件"], log_aligned_wav_s=t,
                              candidate_onset_wav_s=round(onset, 6), onset_family_r=round(best, 4),
                              tail_cast_r=round(tail["mark_cast"], 4), tail_fire_r=round(tail["mark_fire"], 4),
                              prediction=winner if confident else "unresolved"))
    with (OUT / "伏燃印_混音逐条复核.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=tests[0].keys())
        writer.writeheader()
        writer.writerows(tests)

    # Both calls belong to the same placed seal and were present in the original stratified sample.
    token = "r1.area.260"
    chosen = {r["log_cue"]: r for r in tests if r["token"] == token}
    log = next(run.glob("lua_player01_*.log")).read_text(encoding="utf-8", errors="replace")
    calls = {}
    for line in log.splitlines():
        if "event=FEEDBACK_AUDIO " in line and f"token={token} " in line:
            v = dict(re.findall(r"(\w+)=([^\s]+)", line))
            calls[v["kind"]] = dict(tick=int(v["tick"]), log_stamp=line[1:line.index("]")], sound=int(v["sound"]),
                                    native=v["native"], ordinary=int(v["ordinary"]), loops=int(v["loops"]))
    offset = sync["audio_offset_seconds"]
    index = []
    with wave.open(str(recording), "rb") as inp, wave.open(str(OUT / "伏燃印_实机盲听_AB.wav"), "wb") as out:
        out.setparams(inp.getparams())
        rate = inp.getframerate()
        for label, k in zip("AB", ("mark_fire", "mark_cast")):
            onset = chosen[k]["candidate_onset_wav_s"]
            start_frame = round((onset - .12) * rate)
            inp.setpos(start_frame)
            outsec = out.getnframes() / rate
            out.writeframes(inp.readframes(round(1.6 * rate)))
            index.append(dict(label=label, cue=k, token=token, **calls[k], clip_output_s=round(outsec, 3),
                              clip_duration_s=1.6, clip_wav_start_s=round(start_frame/rate, 5),
                              clip_video_start_s=round(start_frame/rate+offset, 5),
                              family_waveform_onset_wav_s=onset, family_waveform_onset_video_s=round(onset+offset, 5)))
            if label == "A":
                out.writeframes(bytes(round(.65*rate)*inp.getsampwidth()*inp.getnchannels()))
    video_start = min(r["clip_video_start_s"] for r in index) - .45
    video_duration = max(r["clip_video_start_s"] for r in index) + 1.6 + .25 - video_start
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{video_start:.6f}", "-i",
                    str(AUDIT / "单人完整实机_原声.mp4"), "-t", f"{video_duration:.6f}", "-map", "0:v:0",
                    "-map", "0:a:0", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "19",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                    str(OUT / "伏燃印_同一枚印的起手与引爆.mp4")], check=True)
    # Decode with the original level and keep a fixed half-second of silence between dry sources.
    with wave.open(str(OUT / "伏燃印_原素材起手与引爆.wav"), "wb") as dry:
        dry.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
        for i, k in enumerate(keys):
            if i:
                dry.writeframes(bytes(44100))
            samples = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(paths[k]), "-ac", "1",
                                               "-ar", "44100", "-f", "s16le", "pipe:1"])
            dry.writeframes(samples)
    result = dict(run=run.name, wav_sha256=digest, recording_sample_rate_hz=rate,
                  source_files={k: dict(path=str(paths[k].relative_to(PROJECT)), sound_object=reader[k]["声音对象"],
                                        sha256=hashlib.sha256(paths[k].read_bytes()).hexdigest(),
                                        duration_s=round(len(originals[k])/RATE, 5)) for k in keys},
                  source_comparison=dict(rate_hz=RATE, method="Decoded mono, no gain or EQ, zero-lag Pearson r; fire-minus-cast RMS level in dB.", windows=windows),
                  mix_method="25 samples per logged cue from the prior report. Align using the highest normalized pre-emphasized onset template peak at either cue. The label is withheld for prediction. Score the unfiltered 0.80–1.25 s section of both sources within +/-12ms. Call a cue only if onset and tail each reach 0.46 and separated by >0.075 from runner-up. Counts describe this fixed recording and criterion, not human listening or general classification accuracy.",
                  classification={k: dict(collections.Counter(t["prediction"] for t in tests if t["log_cue"]==k)) for k in keys},
                  ab_order_and_original_times=index, video_start_s=round(video_start,5), video_duration_s=round(video_duration,5),
                  original_video_offset_from_wav_s=offset)
    (OUT / "伏燃印_音源与混音复核.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
