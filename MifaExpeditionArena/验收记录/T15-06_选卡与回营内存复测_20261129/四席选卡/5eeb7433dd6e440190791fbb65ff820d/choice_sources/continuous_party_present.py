"""Retain the four supervised renderers' unbroken CSV stream from the installed public PresentMon CLI."""
import csv
import json
from pathlib import Path
import subprocess
import threading
import time

from collect_present import SDK


class ContinuousPartyPresent:
    def __init__(self, folder, run_id, seats, seconds):
        self.folder = folder
        self.pids = {int(v["pid"]) for v in seats.values()}
        self.session = "MifaNatural_" + run_id
        self.program = SDK.parent.parent / "bin" / "PresentMon_x64.exe"
        self.rows = {pid: 0 for pid in self.pids}
        self.error = None
        self.start = time.perf_counter()
        self.proc = None
        if not self.program.is_file():
            self.error = "Installed PresentMon CLI unavailable"
            return
        self.command = [str(self.program), "--process_name", "Game_x64h.exe",
                        "--session_name", self.session, "--output_stdout", "--no_console_stats",
                        "--qpc_time", "--v1_metrics", "--no_track_input", "--no_track_gpu",
                        "--terminate_on_proc_exit", "--timed", str(seconds), "--terminate_after_timed"]
        with (folder / "presentmon.log").open("xb") as diagnostics:
            self.proc = subprocess.Popen(self.command, stdout=subprocess.PIPE, stderr=diagnostics,
                                         text=True, encoding="utf-8-sig", errors="replace",
                                         creationflags=subprocess.CREATE_NO_WINDOW)
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            with self.proc.stdout as lines, (self.folder / "presentmon.csv").open(
                    "x", newline="", encoding="utf-8") as output:
                reader = csv.reader(lines)
                writer = csv.writer(output)
                pid_index = None
                for row in reader:
                    if pid_index is None:
                        names = [s.strip().lower() for s in row]
                        if "processid" in names:
                            pid_index = names.index("processid")
                            writer.writerow(row)
                    elif len(row) > pid_index and row[pid_index].strip().isdigit():
                        pid = int(row[pid_index])
                        if pid in self.pids:
                            writer.writerow(row)
                            self.rows[pid] += 1
                            if self.rows[pid] % 600 == 0:
                                output.flush()
        except Exception as exc:
            self.error = repr(exc)

    def finish(self):
        code = None
        if self.proc is not None:
            try:
                code = self.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                # The UUID is exclusive to this playtest and this particular CLI capture.
                try:
                    subprocess.run([str(self.program), "--session_name", self.session, "--terminate_existing_session"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    self.error = str(exc)
                try:
                    code = self.proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.proc.terminate()
                    code = self.proc.wait(timeout=5)
            self.reader.join(timeout=5)
        status = {"source": str(self.program), "session": self.session, "start_qpc_s": self.start,
                  "end_qpc_s": time.perf_counter(), "exit_code": code, "rows_by_bound_pid": self.rows,
                  "error": self.error, "command": getattr(self, "command", None)}
        (self.folder / "presentmon_capture.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
