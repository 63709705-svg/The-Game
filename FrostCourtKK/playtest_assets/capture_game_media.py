"""Mix engine-rendered frames and process-only audio against the native log clock."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys


class GameRecording:
    def __init__(self, pid, folder):
        self.folder = folder
        folder.mkdir()
        self.log = (folder / "audio.log").open("w")
        self.audio = subprocess.Popen([sys.executable, "-B", str(Path(__file__).with_name("capture_game_audio.py")),
            str(pid), str(folder / "audio.wav"), "--seconds", "1100", "--stop", str(folder / "stop")],
            stdout=self.log, stderr=subprocess.STDOUT)

    def finish(self):
        (self.folder / "stop").touch()
        try:
            result = self.audio.wait(timeout=15)
        finally:
            self.log.close()
        if result:
            raise RuntimeError("Game audio capture failed. See audio.log")


def mix(log_dir, captures, output):
    folder = log_dir / "media"
    audio = json.loads((folder / "audio.json").read_text())
    log = next(p for p in log_dir.glob("lua_player*_*.log") if int(p.name.split("_")[1][6:]) == 1)
    pattern = re.compile(r"^\[([0-9-]+ [0-9:.]+)\].*?event=ART_FRAME frame=(\d+)")
    frames = []
    requested = 0
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        match = pattern.search(line)
        if not match:
            continue
        requested += 1
        image = captures / f"art_{log_dir.name}_f{int(match[2]):05d}.png"
        if image.is_file() and image.stat().st_size > 128:
            # Windows stamps a new file as the renderer starts writing its pixels.
            # Native log timestamps follow the simulated clock and can drift after a pause.
            stamp = image.stat().st_birthtime
            frames.append((image,stamp))
    if len(frames) < 2:
        raise RuntimeError("Too few rendered frames in this run")
    manifest = ["ffconcat version 1.0"]
    intervals = []
    for i,(image,stamp) in enumerate(frames):
        duration = max(.001,frames[i+1][1]-stamp) if i+1<len(frames) else .15
        intervals.append(duration)
        manifest.extend([f"file '{image.as_posix()}'",f"duration {duration:.4f}"])
    manifest.append(f"file '{frames[-1][0].as_posix()}'")
    listing = folder / "frames.ffconcat"
    listing.write_text("\n".join(manifest)+"\n",encoding="utf-8")
    offset = audio["first_wall"]-frames[0][1]
    summary = dict(frames=len(frames),requested=requested,frame_clock="Windows file creation during native render export",first_frame_wall=frames[0][1],
                   last_frame_wall=frames[-1][1],max_frame_gap=max(intervals),audio_offset_seconds=offset,
                   median_frame_gap=sorted(intervals)[len(intervals)//2],audio_peak=audio["peak"])
    (folder/"sync.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-threads","4","-f","concat","-safe","0",
        "-i",str(listing),"-itsoffset",str(offset),"-i",str(folder/"audio.wav"),"-map","0:v","-map","1:a",
        "-vf","fps=20,scale=960:540:force_original_aspect_ratio=decrease,pad=960:540:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
        "-c:v","libx264","-threads","6","-preset","veryfast","-crf","21","-c:a","aac","-b:a","160k",
        "-shortest","-movflags","+faststart",str(output)],check=True)
    print(json.dumps(summary))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log_dir",type=Path)
    parser.add_argument("captures",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    mix(args.log_dir,args.captures,args.output)
