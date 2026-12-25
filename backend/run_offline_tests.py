"""Unified offline regression test runner for CropAdvisor backend.

Separates mocked/offline regression tests (`test_*.py`) from live external
API benchmarks (`benchmark_*.py`, `run_auth_test.py`) and enforces non-zero
exit codes on any failure or partial pass count.
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent

LIVE_EXTERNAL_SCRIPTS = (
    "benchmark_classifier.py",
    "benchmark_contextual_classifier.py",
    "benchmark_end_to_end.py",
    "benchmark_english_reports.py",
    "benchmark_languages.py",
    "benchmark_live_multiturn.py",
    "benchmark_optimized_rag.py",
    "benchmark_rag.py",
    "benchmark_scenarios.py",
    "benchmark_weather.py",
    "run_auth_test.py",
)

TOTAL_PASSED_RE = re.compile(r"Total passed:\s*(\d+)/(\d+)")


def discover_offline_tests():
    return sorted(
        p.name for p in BACKEND_DIR.glob("test_*.py")
        if p.is_file()
    )


def run_test_file(filename, env):
    start = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, filename],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
    )
    elapsed = round(time.perf_counter() - start, 2)
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")

    match = TOTAL_PASSED_RE.search(combined)
    silent_mismatch = False
    if match:
        passed_n, total_n = int(match.group(1)), int(match.group(2))
        if passed_n != total_n:
            silent_mismatch = True

    ok = proc.returncode == 0 and not silent_mismatch
    return {
        "file": filename,
        "ok": ok,
        "returncode": proc.returncode,
        "silent_mismatch": silent_mismatch,
        "elapsed": elapsed,
        "output": combined.strip(),
    }


def main(argv=None):
    args = argv if argv is not None else sys.argv[1:]
    all_tests = discover_offline_tests()

    if args:
        selected = []
        for name in args:
            target = name if name.endswith(".py") else f"{name}.py"
            if target not in all_tests:
                print(f"Unknown offline test: {name}", file=sys.stderr)
                return 2
            selected.append(target)
    else:
        selected = all_tests

    # Strip live API credentials so offline tests never hit external services accidentally.
    clean_env = dict(os.environ)
    for key in ("GEMINI_API_KEY", "GOOGLE_CLIENT_ID"):
        clean_env.pop(key, None)
    clean_env["CROPADVISOR_ENV"] = "development"
    clean_env["CROPADVISOR_DISABLE_DOTENV"] = "1"

    print(f"Running {len(selected)} offline regression test file(s)...")
    print(f"Excluded live external scripts ({len(LIVE_EXTERNAL_SCRIPTS)}): {', '.join(LIVE_EXTERNAL_SCRIPTS)}")

    failures = []
    for filename in selected:
        result = run_test_file(filename, clean_env)
        status = "PASS" if result["ok"] else "FAIL"
        print(f"[{status}] {filename} ({result['elapsed']}s)")
        if not result["ok"]:
            failures.append(result)
            print(result["output"])
            print("-" * 60)

    print(f"\nSummary: {len(selected) - len(failures)}/{len(selected)} test files passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
