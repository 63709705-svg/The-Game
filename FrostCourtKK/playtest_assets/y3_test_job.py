"""Run a Windows playtest and its descendants in one private kill-on-close job."""

import ctypes as ct
from ctypes import wintypes as wt
import math
from pathlib import Path
import subprocess
import time


kernel = ct.WinDLL("kernel32", use_last_error=True)
user = ct.WinDLL("user32", use_last_error=True)
shell = ct.WinDLL("shell32", use_last_error=True)
SIZE_T = ct.c_size_t
VOID_P = ct.c_void_p
DWORD_P = ct.POINTER(wt.DWORD)


class StartupInfo(ct.Structure):
    _fields_ = [
        ("cb", wt.DWORD), ("reserved", wt.LPWSTR), ("desktop", wt.LPWSTR), ("title", wt.LPWSTR),
        ("x", wt.DWORD), ("y", wt.DWORD), ("width", wt.DWORD), ("height", wt.DWORD),
        ("chars_x", wt.DWORD), ("chars_y", wt.DWORD), ("fill", wt.DWORD), ("flags", wt.DWORD),
        ("show", wt.WORD), ("reserved_size", wt.WORD), ("reserved_data", VOID_P),
        ("stdin", wt.HANDLE), ("stdout", wt.HANDLE), ("stderr", wt.HANDLE),
    ]


class ExtendedStartupInfo(ct.Structure):
    _fields_ = [("startup", StartupInfo), ("attributes", VOID_P)]


class ProcessInfo(ct.Structure):
    _fields_ = [("process", wt.HANDLE), ("thread", wt.HANDLE), ("pid", wt.DWORD), ("tid", wt.DWORD)]


class ShellExecuteInfo(ct.Structure):
    _fields_ = [
        ("size", wt.DWORD), ("mask", wt.ULONG), ("window", wt.HWND), ("verb", wt.LPCWSTR),
        ("file", wt.LPCWSTR), ("parameters", wt.LPCWSTR), ("directory", wt.LPCWSTR),
        ("show", ct.c_int), ("instance", wt.HINSTANCE), ("id_list", VOID_P), ("class_name", wt.LPCWSTR),
        ("class_key", wt.HKEY), ("hotkey", wt.DWORD), ("icon_or_monitor", wt.HANDLE), ("process", wt.HANDLE),
    ]


class BasicLimits(ct.Structure):
    _fields_ = [
        ("process_time", ct.c_longlong), ("job_time", ct.c_longlong), ("flags", wt.DWORD),
        ("min_working_set", SIZE_T), ("max_working_set", SIZE_T), ("process_limit", wt.DWORD),
        ("affinity", SIZE_T), ("priority_class", wt.DWORD), ("scheduling_class", wt.DWORD),
    ]


class ExtendedLimits(ct.Structure):
    _fields_ = [
        ("basic", BasicLimits), ("io_counts", ct.c_ulonglong * 6),
        ("process_memory", SIZE_T), ("job_memory", SIZE_T),
        ("peak_process_memory", SIZE_T), ("peak_job_memory", SIZE_T),
    ]


class Accounting(ct.Structure):
    _fields_ = [
        ("times", ct.c_longlong * 4), ("page_faults", wt.DWORD), ("total", wt.DWORD),
        ("active", wt.DWORD), ("terminated", wt.DWORD),
    ]


def api(dll, name, returns, *arguments):
    fn = getattr(dll, name)
    fn.argtypes, fn.restype = arguments, returns
    return fn


WINDOW_CALLBACK = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
create_job = api(kernel, "CreateJobObjectW", wt.HANDLE, VOID_P, wt.LPCWSTR)
set_job = api(kernel, "SetInformationJobObject", wt.BOOL, wt.HANDLE, ct.c_int, VOID_P, wt.DWORD)
query_job = api(kernel, "QueryInformationJobObject", wt.BOOL, wt.HANDLE, ct.c_int, VOID_P, wt.DWORD, DWORD_P)
terminate_job = api(kernel, "TerminateJobObject", wt.BOOL, wt.HANDLE, wt.UINT)
init_attrs = api(kernel, "InitializeProcThreadAttributeList", wt.BOOL, VOID_P, wt.DWORD, wt.DWORD, ct.POINTER(SIZE_T))
set_attr = api(kernel, "UpdateProcThreadAttribute", wt.BOOL, VOID_P, wt.DWORD, SIZE_T, VOID_P, SIZE_T, VOID_P, VOID_P)
delete_attrs = api(kernel, "DeleteProcThreadAttributeList", None, VOID_P)
create_process = api(kernel, "CreateProcessW", wt.BOOL, wt.LPCWSTR, wt.LPWSTR, VOID_P, VOID_P, wt.BOOL,
                     wt.DWORD, VOID_P, wt.LPCWSTR, ct.POINTER(ExtendedStartupInfo), ct.POINTER(ProcessInfo))
close_handle = api(kernel, "CloseHandle", wt.BOOL, wt.HANDLE)
wait_handle = api(kernel, "WaitForSingleObject", wt.DWORD, wt.HANDLE, wt.DWORD)
open_process = api(kernel, "OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
process_id = api(kernel, "GetProcessId", wt.DWORD, wt.HANDLE)
terminate_process = api(kernel, "TerminateProcess", wt.BOOL, wt.HANDLE, wt.UINT)
same_object = api(ct.WinDLL("api-ms-win-core-handle-l1-1-0", use_last_error=True),
                  "CompareObjectHandles", wt.BOOL, wt.HANDLE, wt.HANDLE)
shell_execute = api(shell, "ShellExecuteExW", wt.BOOL, ct.POINTER(ShellExecuteInfo))
belongs_to = api(kernel, "IsProcessInJob", wt.BOOL, wt.HANDLE, wt.HANDLE, ct.POINTER(wt.BOOL))
window_pid = api(user, "GetWindowThreadProcessId", wt.DWORD, wt.HWND, DWORD_P)
post_message = api(user, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
enum_windows = api(user, "EnumWindows", wt.BOOL, WINDOW_CALLBACK, wt.LPARAM)

JOB_ACCOUNTING = 1
JOB_PROCESS_IDS = 3
JOB_EXTENDED_LIMITS = 9
KILL_ON_JOB_CLOSE = 0x2000
JOB_LIST_ATTRIBUTE = 0x2000D
EXTENDED_STARTUPINFO_PRESENT = 0x80000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
SYNCHRONIZE = 0x100000
WM_CLOSE = 0x0010
WAIT_TIMEOUT = 258
SEE_MASK_NOCLOSEPROCESS = 0x40


def checked(result):
    if not result:
        raise ct.WinError(ct.get_last_error())
    return result


def _active(handle):
    state = wait_handle(handle, 0)
    if state not in (0, WAIT_TIMEOUT):
        raise ct.WinError(ct.get_last_error())
    return state == WAIT_TIMEOUT


def _post_close_windows(members, job=None, root_handle=None):
    posted = 0

    @WINDOW_CALLBACK
    def visit(hwnd, _):
        nonlocal posted
        pid, current = wt.DWORD(), wt.DWORD()
        window_pid(hwnd, ct.byref(pid))
        if pid.value not in members:
            return True
        handle = None
        try:
            if job is not None:
                inside = wt.BOOL()
                handle = open_process(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
                if not handle or not belongs_to(handle, job, ct.byref(inside)) or not inside:
                    return True
            elif wait_handle(root_handle, 0) != WAIT_TIMEOUT:
                return True
            window_pid(hwnd, ct.byref(current))
            if current.value == pid.value and post_message(hwnd, WM_CLOSE, 0, 0):
                posted += 1
        finally:
            if handle:
                close_handle(handle)
        return True

    if members:
        checked(enum_windows(visit, 0))
    return posted


class TestJob:
    """Start at context entry or explicitly with start(). Supply argv without the executable."""

    def __init__(self, exe_path, args, cwd=None):
        self._exe = Path(exe_path).resolve()
        self._cwd = str(Path(cwd).resolve() if cwd is not None else self._exe.parent)
        self._argv = [str(self._exe), *(str(arg) for arg in args)]
        self._job = self._process = None
        self._pid = 0
        self._closed = False

    def start(self):
        if self._closed or self._job is not None:
            raise RuntimeError("TestJob has already been started or closed")
        info = ProcessInfo()
        job = checked(create_job(None, None))  # Unnamed, non-inheritable handle.
        try:
            limits = ExtendedLimits()
            limits.basic.flags = KILL_ON_JOB_CLOSE  # Breakaway is deliberately disabled.
            checked(set_job(job, JOB_EXTENDED_LIMITS, ct.byref(limits), ct.sizeof(limits)))
            size = SIZE_T()
            init_attrs(None, 1, 0, ct.byref(size))
            if not size.value:
                raise ct.WinError(ct.get_last_error())
            storage = ct.create_string_buffer(size.value)
            checked(init_attrs(storage, 1, 0, ct.byref(size)))
            try:
                jobs = (wt.HANDLE * 1)(job)
                checked(set_attr(storage, 0, JOB_LIST_ATTRIBUTE, jobs, ct.sizeof(jobs), None, None))
                startup = ExtendedStartupInfo()
                startup.startup.cb = ct.sizeof(startup)
                startup.attributes = ct.addressof(storage)
                command = ct.create_unicode_buffer(subprocess.list2cmdline(self._argv))
                # Creation and job assignment are atomic. No suspended process can escape a failing assignment.
                checked(create_process(str(self._exe), command, None, None, False, EXTENDED_STARTUPINFO_PRESENT,
                                       None, self._cwd, ct.byref(startup), ct.byref(info)))
            finally:
                delete_attrs(storage)
            self._job, self._process, self._pid = job, info.process, info.pid
        except BaseException:
            if info.process:
                close_handle(info.process)
            close_handle(job)  # Includes descendants if CreateProcessW succeeded just before an interruption.
            raise
        finally:
            if info.thread:
                close_handle(info.thread)
        return self

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    @property
    def root_process_handle(self):
        """Borrow the original child handle. Its supervisor retains ownership."""
        return self._process

    @property
    def root_pid(self):
        return self._pid

    @property
    def active_process_count(self):
        if self._job is None:
            return 0
        counters = Accounting()
        checked(query_job(self._job, JOB_ACCOUNTING, ct.byref(counters), ct.sizeof(counters), None))
        return counters.active

    def _members(self):
        capacity = max(8, self.active_process_count)
        while True:
            data = ct.create_string_buffer(8 + capacity * ct.sizeof(SIZE_T))
            if query_job(self._job, JOB_PROCESS_IDS, data, ct.sizeof(data), None):
                count = wt.DWORD.from_buffer(data, 4).value
                return set((SIZE_T * count).from_buffer(data, 8))
            error = ct.get_last_error()
            if error not in (122, 234):  # A descendant may have started since the accounting query.
                raise ct.WinError(error)
            capacity *= 2

    def graceful_close(self):
        """Best-effort WM_CLOSE to current job-member top-level windows. Returns successful posts."""
        if self._job is None:
            return 0
        return _post_close_windows(self._members(), job=self._job)

    def owns_process(self, handle):
        inside = wt.BOOL()
        checked(belongs_to(handle, self._job, ct.byref(inside)))
        return bool(inside.value)

    def interrupt_client(self, pid, created_filetime, exit_code):
        """Interrupt a renderer identified by a live native log, never the editor launcher."""
        if self._job is None or pid == self._pid or pid not in self._members():
            raise RuntimeError("The selected test client is not a child of this playtest job.")
        handle = checked(open_process(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE | PROCESS_TERMINATE, False, pid))
        try:
            inside = wt.BOOL()
            checked(belongs_to(handle, self._job, ct.byref(inside)))
            times = [wt.FILETIME() for _ in range(4)]
            get_times = api(kernel, "GetProcessTimes", wt.BOOL, wt.HANDLE, *([ct.POINTER(wt.FILETIME)] * 4))
            checked(get_times(handle, *(ct.byref(t) for t in times)))
            when = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
            path = ct.create_unicode_buffer(32768)
            size = wt.DWORD(len(path))
            image_name = api(kernel, "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPWSTR, DWORD_P)
            checked(image_name(handle, 0, path, ct.byref(size)))
            if not inside.value or when != created_filetime or Path(path.value).resolve() != self._exe:
                raise RuntimeError("The game executable, process identity or job membership changed before interruption.")
            checked(terminate_process(handle, exit_code))
            if wait_handle(handle, 5000) != 0:
                raise RuntimeError("The test client did not confirm process exit.")
            actual = wt.DWORD()
            get_code = api(kernel, "GetExitCodeProcess", wt.BOOL, wt.HANDLE, DWORD_P)
            checked(get_code(handle, ct.byref(actual)))
            if actual.value != exit_code:
                raise RuntimeError("The renderer exited independently before the simulated interruption.")
        finally:
            close_handle(handle)

    def close(self, timeout=10.0):
        """Terminate the private job and verify it emptied. A timeout leaves its handle available for retry."""
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("timeout must be finite and nonnegative")
        if self._job is not None:
            deadline = time.monotonic() + timeout
            children = []
            try:
                for pid in self._members() - {self._pid}:
                    handle = open_process(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid)
                    if handle:
                        inside = wt.BOOL()
                        if belongs_to(handle, self._job, ct.byref(inside)) and inside:
                            children.append(handle)
                        else:
                            close_handle(handle)
                if self.active_process_count:
                    checked(terminate_job(self._job, 1))
                # Job accounting can drop to zero before a terminating process handle is signaled.
                for handle in [self._process, *children]:
                    remaining_ms = max(0, math.ceil((deadline - time.monotonic()) * 1000))
                    state = wait_handle(handle, min(remaining_ms, 0xFFFFFFFE))
                    if state == WAIT_TIMEOUT:
                        raise TimeoutError(f"Test job rooted at PID {self._pid} is still exiting")
                    if state != 0:
                        raise ct.WinError(ct.get_last_error())
                while self.active_process_count:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError(f"Test job rooted at PID {self._pid} still has active processes")
                    time.sleep(min(0.05, remaining))
            finally:
                for handle in children:
                    close_handle(handle)
            close_handle(self._process)
            close_handle(self._job)
            self._process = self._job = None
        self._closed = True


class ShellTestProcess:
    """Supervise only the exact single client returned by the Windows default open verb."""

    def __init__(self, exe_path, args, cwd=None):
        self._exe = Path(exe_path).resolve()
        self._cwd = str(Path(cwd).resolve() if cwd is not None else self._exe.parent)
        self._params = subprocess.list2cmdline([str(arg) for arg in args])
        self._process = self._terminable = None
        self._pid = 0
        self._attempted = self._grace_requested = False

    def start(self):
        if self._attempted:
            raise RuntimeError("Shell launch already attempted; do not relaunch")
        self._attempted = True
        if not self._exe.is_file():
            raise FileNotFoundError(str(self._exe))
        info = ShellExecuteInfo()
        info.size, info.mask, info.show = ct.sizeof(info), SEE_MASK_NOCLOSEPROCESS, 1
        info.verb, info.file, info.parameters, info.directory = "open", str(self._exe), self._params, self._cwd
        checked(shell_execute(ct.byref(info)))
        if not info.process:
            raise RuntimeError("Shell accepted the launch but supplied no process handle; do not relaunch")
        self._process = info.process
        try:
            self._pid = checked(process_id(self._process))
            if not _active(self._process):
                raise RuntimeError("the shell-returned process exited before supervision began")
            handle = checked(open_process(PROCESS_TERMINATE | SYNCHRONIZE, False, self._pid))
            if not same_object(self._process, handle):
                close_handle(handle)
                raise RuntimeError("the reopened process handle identifies a different kernel object")
            self._terminable = handle
            if not _active(self._process):
                raise RuntimeError("the shell-returned process exited during supervision setup")
        except BaseException as exc:
            # If setup failed after launch, attempt cleanup using only the original returned object.
            cleanup = "termination unconfirmed"
            try:
                if self._pid:
                    self.graceful_close()
                handle = self._terminable or self._process
                if not _active(self._process) or terminate_process(handle, 1):
                    if wait_handle(self._process, 3000) == 0:
                        cleanup = "process exited"
            except OSError as cleanup_error:
                cleanup = f"termination unconfirmed ({cleanup_error})"
            finally:
                self._release()
            raise RuntimeError(f"Shell supervision failed for PID {self._pid}: {exc}; {cleanup}; do not relaunch") from exc
        return self

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    @property
    def root_process_handle(self):
        """Borrow the original child handle. Its supervisor retains ownership."""
        return self._process

    @property
    def root_pid(self):
        return self._pid

    @property
    def active_process_count(self):
        return int(bool(self._process) and _active(self._process))

    def graceful_close(self):
        self._grace_requested = True
        if not self.active_process_count:
            return 0
        return _post_close_windows({self._pid}, root_handle=self._process)

    def _release(self):
        for handle in (self._terminable, self._process):
            if handle:
                close_handle(handle)
        self._process = self._terminable = None

    def close(self, timeout=10.0):
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("timeout must be finite and nonnegative")
        self._attempted = True
        if not self._process:
            return
        deadline = time.monotonic() + timeout
        if self.active_process_count and not self._grace_requested:
            self.graceful_close()
            wait_handle(self._process, min(350, math.ceil(timeout * 1000)))
        if self.active_process_count:
            if not terminate_process(self._terminable, 1):
                error = ct.get_last_error()
                if self.active_process_count:  # It may have exited naturally between query and terminate.
                    raise ct.WinError(error)
            remaining = max(0, math.ceil((deadline - time.monotonic()) * 1000))
            state = wait_handle(self._process, min(remaining, 0xFFFFFFFE))
            if state == WAIT_TIMEOUT:
                raise TimeoutError(f"Shell test PID {self._pid} has not exited")
            if state != 0:
                raise ct.WinError(ct.get_last_error())
        self._release()
