"""Lifecycle, recovery, and routing manager for CropAdvisor persistent voice workers."""

from __future__ import annotations

import atexit
import collections
import concurrent.futures
import ctypes
import ctypes.wintypes
import json
import logging
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import wave
from pathlib import Path
from typing import Any, Optional

try:
    from . import voice_router
    from .whisper_engine import WhisperEngine
except ImportError:
    import voice_router
    from whisper_engine import WhisperEngine

logger = logging.getLogger("cropadvisor.voice.workers")

BASE_DIR = Path(__file__).resolve().parent
INDIC_WORKER_SCRIPT = BASE_DIR / "indic_worker.py"


class WorkerError(RuntimeError):
    """Base error for worker execution failures."""


class WorkerUnavailableError(WorkerError):
    """Raised when a required worker is unavailable or failed to start."""


class InferenceTimeoutError(WorkerError):
    """Raised when an inference or conversion step exceeds the configured timeout."""


class InferenceBusyError(WorkerError):
    """Raised when a timed-out in-process inference has not yet finished."""


class AudioDecodeError(WorkerError):
    """Raised when uploaded audio cannot be decoded by FFmpeg or Whisper."""


def get_process_memory_mb(pid: Optional[int] = None) -> Optional[dict[str, float]]:
    """Return current and peak Working Set RAM in MiB on Windows."""
    if os.name != "nt":
        return None

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.wintypes.DWORD),
            ("PageFaultCount", ctypes.wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    kernel32 = ctypes.windll.kernel32
    psapi = ctypes.windll.psapi
    kernel32.GetCurrentProcess.restype = ctypes.wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.BOOL, ctypes.wintypes.DWORD]
    kernel32.OpenProcess.restype = ctypes.wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
    kernel32.CloseHandle.restype = ctypes.wintypes.BOOL
    psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.wintypes.HANDLE,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
        ctypes.wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = ctypes.wintypes.BOOL

    close_handle = False
    if pid is None or pid == os.getpid():
        handle = kernel32.GetCurrentProcess()
    else:
        # PROCESS_QUERY_LIMITED_INFORMATION (0x1000) | PROCESS_VM_READ (0x0010)
        handle = kernel32.OpenProcess(0x1010, False, int(pid))
        if not handle:
            return None
        close_handle = True

    try:
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
            return None
        mib = 1024 * 1024
        return {
            "rss_mb": round(pmc.WorkingSetSize / mib, 1),
            "peak_rss_mb": round(pmc.PeakWorkingSetSize / mib, 1),
        }
    finally:
        if close_handle:
            kernel32.CloseHandle(handle)


def _is_16khz_mono_pcm16_wav(audio_path: Path) -> bool:
    """Return True if audio_path is already a 16 kHz mono 16-bit PCM WAV."""
    if audio_path.suffix.lower() != ".wav":
        return False
    try:
        with wave.open(str(audio_path), "rb") as wav_file:
            return (
                wav_file.getnchannels() == 1
                and wav_file.getframerate() == 16000
                and wav_file.getsampwidth() == 2
                and wav_file.getcomptype() == "NONE"
            )
    except Exception:
        return False


def _create_kill_on_close_job() -> Optional[int]:
    """Create a Windows Job Object configured with JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE."""
    if os.name != "nt":
        return None

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", ctypes.wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", ctypes.wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", ctypes.wintypes.DWORD),
            ("SchedulingClass", ctypes.wintypes.DWORD),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.wintypes.LPCWSTR]
    kernel32.CreateJobObjectW.restype = ctypes.wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        ctypes.wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = ctypes.wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
        kernel32.CloseHandle(job)
        return None
    return int(job)


def _assign_process_to_job(job_handle: Optional[int], proc: subprocess.Popen[str]) -> None:
    if os.name != "nt" or not job_handle:
        return
    kernel32 = ctypes.windll.kernel32
    kernel32.AssignProcessToJobObject.argtypes = [ctypes.wintypes.HANDLE, ctypes.wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = ctypes.wintypes.BOOL
    kernel32.AssignProcessToJobObject(ctypes.wintypes.HANDLE(job_handle), ctypes.wintypes.HANDLE(int(proc._handle)))


def _close_handle(handle: Optional[int]) -> None:
    if os.name == "nt" and handle:
        kernel32 = ctypes.windll.kernel32
        kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
        kernel32.CloseHandle(ctypes.wintypes.HANDLE(handle))


class IndicWorkerProcess:
    """Manages one persistent voice/.venv-indic subprocess over JSON stdin/stdout."""

    def __init__(
        self,
        python_exe: Path,
        script_path: Path,
        worker_name: str = "indic-worker",
        strip_fish_env: bool = False,
    ) -> None:
        self.python_exe = python_exe
        self.script_path = script_path
        self.worker_name = worker_name
        self.strip_fish_env = strip_fish_env
        self._proc: Optional[subprocess.Popen[str]] = None
        self._worker_pid: Optional[int] = None
        self._job_handle: Optional[int] = None
        self._write_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending: dict[str, queue.Queue[dict[str, Any]]] = {}
        self._ready_event = threading.Event()
        self._startup_payload: Optional[dict[str, Any]] = None
        self._stderr_tail: collections.deque[str] = collections.deque(maxlen=50)
        self._stdout_thread: Optional[threading.Thread] = None
        self._stderr_thread: Optional[threading.Thread] = None
        self.load_seconds: Optional[float] = None
        self.last_error: Optional[str] = None

    @property
    def startup_info(self) -> dict[str, Any]:
        return dict(self._startup_payload or {})

    @property
    def pid(self) -> Optional[int]:
        return self._worker_pid or (self._proc.pid if self._proc is not None else None)

    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def is_ready(self) -> bool:
        return (
            self.is_alive()
            and self._ready_event.is_set()
            and self._startup_payload is not None
            and self._startup_payload.get("type") == "ready"
        )

    def start(self, startup_timeout_s: float) -> None:
        """Spawn the worker subprocess and wait for its ready handshake."""
        if not self.python_exe.is_file():
            raise WorkerUnavailableError(f"Indic Python not found: {self.python_exe}")
        if not self.script_path.is_file():
            raise WorkerUnavailableError(f"Indic worker script not found: {self.script_path}")

        self._ready_event.clear()
        self._startup_payload = None
        self._stderr_tail.clear()
        self.last_error = None

        env = os.environ.copy()
        if self.strip_fish_env:
            for key in list(env.keys()):
                upper = key.upper()
                if upper == "FISH_API_KEY" or upper.startswith("FISH_"):
                    env.pop(key, None)
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        self._job_handle = _create_kill_on_close_job()
        self._proc = subprocess.Popen(
            [str(self.python_exe), "-u", str(self.script_path)],
            cwd=str(BASE_DIR),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        _assign_process_to_job(self._job_handle, self._proc)

        self._stdout_thread = threading.Thread(
            target=self._read_stdout_loop,
            name=f"{self.worker_name}-stdout",
            daemon=True,
        )
        self._stderr_thread = threading.Thread(
            target=self._drain_stderr_loop,
            name=f"{self.worker_name}-stderr",
            daemon=True,
        )
        self._stdout_thread.start()
        self._stderr_thread.start()

        if not self._ready_event.wait(timeout=startup_timeout_s):
            self.force_kill()
            self.last_error = f"Indic worker startup timed out after {startup_timeout_s:.1f}s"
            raise WorkerUnavailableError(self.last_error)

        payload = self._startup_payload or {}
        if payload.get("type") != "ready":
            err = payload.get("error") or "Indic worker exited during startup"
            tail = "\n".join(self._stderr_tail)
            self.force_kill()
            self.last_error = f"{err}" + (f" ({tail})" if tail else "")
            raise WorkerUnavailableError(self.last_error)

        self.load_seconds = payload.get("load_seconds")
        self._worker_pid = payload.get("pid")

    def _read_stdout_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        try:
            for raw_line in self._proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    logger.warning("Non-JSON line from indic_worker stdout: %s", line)
                    continue

                msg_type = msg.get("type")
                if msg_type in ("ready", "startup_error") and not self._ready_event.is_set():
                    self._startup_payload = msg
                    self._ready_event.set()
                    continue

                req_id = msg.get("id")
                if req_id:
                    with self._pending_lock:
                        waiter = self._pending.pop(req_id, None)
                    if waiter is not None:
                        waiter.put_nowait(msg)
        finally:
            if not self._ready_event.is_set():
                tail = "\n".join(self._stderr_tail)
                self._startup_payload = {
                    "type": "startup_error",
                    "error": tail or "Indic worker terminated unexpectedly during startup",
                }
                self._ready_event.set()
            self._fail_all_pending("Indic worker process terminated unexpectedly.")

    def _drain_stderr_loop(self) -> None:
        assert self._proc is not None and self._proc.stderr is not None
        for raw_line in self._proc.stderr:
            line = raw_line.rstrip("\r\n")
            if line:
                self._stderr_tail.append(line)
                logger.debug("[indic_worker stderr] %s", line)

    def _fail_all_pending(self, reason: str) -> None:
        with self._pending_lock:
            pending_items = list(self._pending.items())
            self._pending.clear()
        for req_id, waiter in pending_items:
            waiter.put_nowait({"id": req_id, "ok": False, "error": reason, "error_type": "WorkerCrashed"})

    def request(self, cmd: str, timeout_s: float, **kwargs: Any) -> dict[str, Any]:
        """Send a JSON command with a unique request ID and await its matched response."""
        if not self.is_ready():
            raise WorkerUnavailableError("Indic worker is not ready.")

        req_id = uuid.uuid4().hex
        waiter: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
        payload = {"id": req_id, "cmd": cmd, **kwargs}

        with self._pending_lock:
            self._pending[req_id] = waiter

        try:
            with self._write_lock:
                assert self._proc is not None and self._proc.stdin is not None
                self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                self._proc.stdin.flush()
        except Exception as exc:
            with self._pending_lock:
                self._pending.pop(req_id, None)
            raise WorkerUnavailableError(f"Failed writing to Indic worker: {exc}") from exc

        try:
            response = waiter.get(timeout=timeout_s)
        except queue.Empty as exc:
            with self._pending_lock:
                self._pending.pop(req_id, None)
            self.last_error = f"Indic worker command '{cmd}' timed out after {timeout_s:.1f}s"
            raise InferenceTimeoutError(self.last_error) from exc

        if not response.get("ok"):
            err_type = response.get("error_type", "WorkerError")
            err_msg = response.get("error", "Unknown Indic worker error")
            if err_type == "WorkerCrashed":
                raise WorkerUnavailableError(err_msg)
            if err_type == "ValueError":
                raise ValueError(err_msg)
            if err_type == "FileNotFoundError":
                raise FileNotFoundError(err_msg)
            raise WorkerError(f"{err_type}: {err_msg}")

        return response

    def shutdown(self, timeout_s: float = 5.0) -> None:
        """Gracefully ask the worker to exit, then terminate/kill if still alive."""
        proc = self._proc
        if proc is None:
            return
        if proc.poll() is not None:
            self._proc = None
            return

        try:
            if self.is_ready() and proc.stdin is not None:
                req_id = uuid.uuid4().hex
                with self._write_lock:
                    proc.stdin.write(json.dumps({"id": req_id, "cmd": "shutdown"}) + "\n")
                    proc.stdin.flush()
                    proc.stdin.close()
                proc.wait(timeout=timeout_s)
                self._proc = None
                self._worker_pid = None
                _close_handle(self._job_handle)
                self._job_handle = None
                return
        except Exception:
            pass

        self.force_kill()

    def force_kill(self) -> None:
        """Terminate and reap both the real worker interpreter and launcher stub."""
        proc = self._proc
        worker_pid = self._worker_pid
        try:
            if proc is not None and proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except Exception:
            pass
        if os.name == "nt" and worker_pid and (proc is None or worker_pid != proc.pid):
            try:
                kernel32 = ctypes.windll.kernel32
                handle = kernel32.OpenProcess(0x0001, False, int(worker_pid))
                if handle:
                    try:
                        kernel32.TerminateProcess(handle, 1)
                    finally:
                        kernel32.CloseHandle(handle)
            except Exception:
                pass
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3.0)
            except Exception:
                pass
        self._proc = None
        self._worker_pid = None
        _close_handle(self._job_handle)
        self._job_handle = None


class WorkerManager:
    """Coordinates persistent Whisper Small and IndicConformer workers."""

    def __init__(
        self,
        startup_timeout_s: Optional[float] = None,
        inference_timeout_s: Optional[float] = None,
    ) -> None:
        self.startup_timeout_s = startup_timeout_s or float(
            os.getenv("VOICE_WORKER_STARTUP_TIMEOUT_S", "120")
        )
        self.inference_timeout_s = inference_timeout_s or float(
            os.getenv("VOICE_INFERENCE_TIMEOUT_S", "60")
        )

        self.whisper = WhisperEngine()
        self._indic: Optional[IndicWorkerProcess] = None
        self._whisper_executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="whisper-infer",
        )
        self._active_whisper_future: Optional[concurrent.futures.Future[Any]] = None

        self._lifecycle_lock = threading.Lock()
        self._inference_lock = threading.Lock()
        self._shutting_down = False
        self._startup_done = threading.Event()
        self._startup_thread: Optional[threading.Thread] = None

        self.whisper_state = "stopped"
        self.whisper_error: Optional[str] = None
        self.indic_state = "stopped"
        self.indic_error: Optional[str] = None
        self.indic_restarts = 0
        self.ffmpeg_warmed = False

        atexit.register(self.shutdown)

    @property
    def is_inference_busy(self) -> bool:
        return self._inference_lock.locked() or (
            self._active_whisper_future is not None and not self._active_whisper_future.done()
        )

    def cleanup_temp_dir(self, temp_dir: str | Path) -> None:
        """Delete temp_dir immediately, or defer until any timed-out Whisper thread finishes."""
        fut = self._active_whisper_future
        if fut is not None and not fut.done():
            fut.add_done_callback(lambda _f: shutil.rmtree(temp_dir, ignore_errors=True))
            return
        shutil.rmtree(temp_dir, ignore_errors=True)

    def start_background_warmup(self) -> None:
        """Start loading Whisper, FFmpeg, and IndicConformer in background threads."""
        self._shutting_down = False
        self._startup_done.clear()
        self._startup_thread = threading.Thread(
            target=self._warmup_all,
            name="voice-workers-warmup",
            daemon=True,
        )
        self._startup_thread.start()

    def _warmup_all(self) -> None:
        t_whisper = threading.Thread(target=self._init_whisper, name="warmup-whisper", daemon=True)
        t_indic = threading.Thread(target=self._init_indic, name="warmup-indic", daemon=True)
        t_ffmpeg = threading.Thread(target=self._warmup_ffmpeg, name="warmup-ffmpeg", daemon=True)

        t_whisper.start()
        t_indic.start()
        t_ffmpeg.start()

        t_whisper.join()
        t_indic.join()
        t_ffmpeg.join()
        self._startup_done.set()

    def _warmup_ffmpeg(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.ffmpeg_warmed = False
            return
        try:
            subprocess.run(
                ["ffmpeg", "-version"],
                capture_output=True,
                timeout=15.0,
                check=False,
            )
            self.ffmpeg_warmed = True
        except Exception:
            self.ffmpeg_warmed = False

    def _init_whisper(self) -> None:
        self.whisper_state = "loading"
        self.whisper_error = None
        try:
            self.whisper.load()
            self.whisper_state = "ready"
        except Exception as exc:
            self.whisper_state = "error"
            self.whisper_error = str(exc)
            logger.exception("Failed to load Whisper Small model.")

    def _init_indic(self) -> None:
        with self._lifecycle_lock:
            if self._shutting_down:
                return
            if self._indic is not None and self._indic.is_ready():
                self.indic_state = "ready"
                return

            self.indic_state = "loading" if self.indic_restarts == 0 else "restarting"
            self.indic_error = None
            if self._indic is not None:
                self._indic.force_kill()

            worker = IndicWorkerProcess(voice_router.INDIC_PYTHON, INDIC_WORKER_SCRIPT)
            try:
                worker.start(self.startup_timeout_s)
                self._indic = worker
                self.indic_state = "ready"
            except Exception as exc:
                worker.force_kill()
                self._indic = None
                self.indic_state = "error"
                self.indic_error = str(exc)
                logger.exception("Failed to start IndicConformer worker.")

    def ensure_whisper_ready(self) -> None:
        if self.whisper.is_loaded and self.whisper_state == "ready":
            return
        if self._startup_thread is not None and not self._startup_done.is_set():
            deadline = time.monotonic() + self.startup_timeout_s
            while not self.whisper.is_loaded and self.whisper_state == "loading":
                if time.monotonic() >= deadline:
                    raise WorkerUnavailableError("Timed out waiting for Whisper model readiness.")
                time.sleep(0.1)
        if not self.whisper.is_loaded:
            self._init_whisper()
        if not self.whisper.is_loaded:
            raise WorkerUnavailableError(self.whisper_error or "Whisper model is unavailable.")

    def ensure_indic_ready(self) -> IndicWorkerProcess:
        if self._shutting_down:
            raise WorkerUnavailableError("Voice service is shutting down.")

        if self._indic is not None and self._indic.is_ready():
            return self._indic

        # Wait if initial background startup is currently loading IndicConformer.
        deadline = time.monotonic() + self.startup_timeout_s
        while self.indic_state in ("loading", "restarting"):
            if time.monotonic() >= deadline:
                raise WorkerUnavailableError("Timed out waiting for IndicConformer worker startup.")
            if self._indic is not None and self._indic.is_ready():
                return self._indic
            time.sleep(0.1)

        if self._indic is not None and self._indic.is_ready():
            return self._indic

        # Worker died or was not started yet -> recover/start.
        if self._indic is not None and not self._indic.is_alive():
            logger.warning("IndicConformer worker exited unexpectedly; respawning...")
            self.indic_restarts += 1

        self._init_indic()
        if self._indic is None or not self._indic.is_ready():
            raise WorkerUnavailableError(self.indic_error or "IndicConformer worker is unavailable.")
        return self._indic

    def _convert_to_wav(self, audio_path: Path, folder: str, timeout_s: float) -> Path:
        wav_path = Path(folder) / "audio.wav"
        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-y",
                    "-i",
                    str(audio_path),
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-c:a",
                    "pcm_s16le",
                    str(wav_path),
                ],
                stdin=subprocess.DEVNULL,
                check=True,
                capture_output=True,
                timeout=timeout_s,
            )
            return wav_path
        except subprocess.TimeoutExpired as exc:
            raise InferenceTimeoutError(
                f"FFmpeg audio conversion timed out after {timeout_s:.1f}s."
            ) from exc
        except subprocess.CalledProcessError as exc:
            stderr_text = (exc.stderr or b"").decode("utf-8", errors="replace")
            raise AudioDecodeError(stderr_text or "FFmpeg failed to decode audio.") from exc

    def _run_indic_transcription(self, audio_path: Path, language: str) -> dict[str, Any]:
        direct_wav = _is_16khz_mono_pcm16_wav(audio_path)

        def _invoke_with_wav(wav_file: Path) -> dict[str, Any]:
            for attempt in range(2):
                worker = self.ensure_indic_ready()
                try:
                    resp = worker.request(
                        "transcribe",
                        timeout_s=self.inference_timeout_s,
                        wav_path=str(wav_file),
                        language=language,
                    )
                    return {"status": "success", **resp["result"]}
                except InferenceTimeoutError:
                    # Kill and reap timed-out worker before releasing inference lock.
                    logger.error("IndicConformer timed out; terminating and respawning worker.")
                    worker.force_kill()
                    self._indic = None
                    self.indic_state = "restarting"
                    self.indic_restarts += 1
                    threading.Thread(target=self._init_indic, name="recover-indic", daemon=True).start()
                    raise
                except WorkerUnavailableError:
                    # Worker crashed mid-request: kill dead instance and retry once after respawn.
                    logger.warning("IndicConformer worker crashed (attempt %d); recovering...", attempt + 1)
                    worker.force_kill()
                    self._indic = None
                    self.indic_restarts += 1
                    self.indic_state = "crashed"
                    if attempt == 1:
                        raise

            raise WorkerUnavailableError("IndicConformer worker failed after recovery attempt.")

        if direct_wav:
            return _invoke_with_wav(audio_path)

        with tempfile.TemporaryDirectory(prefix="cropadvisor_wav_") as folder:
            wav_path = self._convert_to_wav(audio_path, folder, timeout_s=self.inference_timeout_s)
            return _invoke_with_wav(wav_path)

    def process_audio(self, audio_path: Path | str, language: Optional[str] = None) -> dict[str, Any]:
        """Route and transcribe audio using persistent Whisper and IndicConformer workers."""
        resolved = Path(audio_path).resolve()
        if not resolved.is_file():
            raise FileNotFoundError(str(resolved))

        if not self._inference_lock.acquire(blocking=False):
            raise InferenceBusyError(
                "Another transcription (or timed-out in-process inference) is still running."
            )

        try:
            if self._active_whisper_future is not None and not self._active_whisper_future.done():
                raise InferenceBusyError(
                    "A previously timed-out Whisper inference is still running; please retry shortly."
                )

            target_language = language

            if target_language is None:
                self.ensure_whisper_ready()
                fut = self._whisper_executor.submit(self.whisper.detect_and_maybe_transcribe, resolved)
                self._active_whisper_future = fut
                try:
                    outcome = fut.result(timeout=self.inference_timeout_s)
                    self._active_whisper_future = None
                except concurrent.futures.TimeoutError as exc:
                    raise InferenceTimeoutError(
                        f"Whisper language detection timed out after {self.inference_timeout_s:.1f}s."
                    ) from exc
                except Exception as exc:
                    self._active_whisper_future = None
                    raise AudioDecodeError(str(exc)) from exc

                if outcome["status"] in ("confirmation_required", "success"):
                    return outcome
                target_language = outcome["language"]

            if target_language == "en":
                self.ensure_whisper_ready()
                fut = self._whisper_executor.submit(self.whisper.transcribe_english, resolved)
                self._active_whisper_future = fut
                try:
                    result = fut.result(timeout=self.inference_timeout_s)
                    self._active_whisper_future = None
                except concurrent.futures.TimeoutError as exc:
                    raise InferenceTimeoutError(
                        f"Whisper transcription timed out after {self.inference_timeout_s:.1f}s."
                    ) from exc
                except Exception as exc:
                    self._active_whisper_future = None
                    raise AudioDecodeError(str(exc)) from exc
                return {"status": "success", **result}

            if target_language in ("ta", "kn"):
                return self._run_indic_transcription(resolved, target_language)

            raise ValueError(f"Unsupported language: {target_language}")
        finally:
            self._inference_lock.release()

    def ping_indic(self) -> bool:
        """Actively verify Indic worker responsiveness if ready."""
        if self._indic is None or not self._indic.is_ready():
            return False
        if self._inference_lock.locked():
            # Avoid blocking health checks while an inference holds the worker.
            return self._indic.is_alive()
        try:
            self._indic.request("ping", timeout_s=2.0)
            return True
        except Exception:
            return False

    def get_worker_status(self) -> dict[str, Any]:
        """Return detailed readiness and RAM usage for both persistent workers."""
        indic = self._indic
        if indic is not None and not indic.is_alive() and self.indic_state == "ready":
            self.indic_state = "crashed"

        service_mem = get_process_memory_mb(os.getpid())
        indic_pid = indic.pid if (indic is not None and indic.is_alive()) else None
        indic_mem = get_process_memory_mb(indic_pid) if indic_pid else None

        total_rss = None
        if service_mem and indic_mem:
            total_rss = round(service_mem["rss_mb"] + indic_mem["rss_mb"], 1)
        elif service_mem:
            total_rss = service_mem["rss_mb"]

        whisper_ready = self.whisper.is_loaded and self.whisper_state == "ready"
        indic_ready = indic is not None and indic.is_ready() and self.indic_state == "ready"

        return {
            "whisper_small": {
                "ready": whisper_ready,
                "state": self.whisper_state,
                "load_seconds": self.whisper.load_seconds,
                "pid": os.getpid(),
                "memory_mb": service_mem,
                "error": self.whisper_error,
            },
            "indic_conformer": {
                "ready": indic_ready,
                "state": self.indic_state,
                "load_seconds": indic.load_seconds if indic else None,
                "pid": indic_pid,
                "restarts": self.indic_restarts,
                "memory_mb": indic_mem,
                "error": self.indic_error,
            },
            "total_rss_mb": total_rss,
        }

    def shutdown(self) -> None:
        """Gracefully stop persistent workers and clean up child processes."""
        if self._shutting_down:
            return
        self._shutting_down = True
        with self._lifecycle_lock:
            if self._indic is not None:
                self._indic.shutdown(timeout_s=5.0)
                self._indic = None
            self.indic_state = "stopped"
        self._whisper_executor.shutdown(wait=False)
