"""Test whether a CLI can read JSON artifacts written by real PowerShell hosts."""

import argparse
import codecs
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SHELLS = {"ps51": "powershell.exe", "ps7": "pwsh.exe"}
TIMEOUT = 90
SHELL_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$plan = Get-Content -LiteralPath $env:ROUNDTRIP_SHELL_PLAN -Raw -Encoding UTF8 | ConvertFrom-Json
$exe = $plan.executable
$argv = @($plan.arguments)
& $exe @argv > $plan.artifact
exit $LASTEXITCODE
"""


def canonical(raw):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key!r}")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")

    payload = json.loads(
        raw, object_pairs_hook=unique_keys, parse_constant=invalid_constant
    )
    return json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def encoding_label(raw):
    for bom, label in (
        (codecs.BOM_UTF32_LE, "UTF-32LE BOM"),
        (codecs.BOM_UTF32_BE, "UTF-32BE BOM"),
        (codecs.BOM_UTF8, "UTF-8 BOM"),
        (codecs.BOM_UTF16_LE, "UTF-16LE BOM"),
        (codecs.BOM_UTF16_BE, "UTF-16BE BOM"),
    ):
        if raw.startswith(bom):
            return label
    return "no BOM"


def expand(value, names):
    def replacement(match):
        name = match.group(1)
        if name.startswith("env:"):
            key = name.removeprefix("env:")
            if key not in os.environ:
                raise ValueError(f"Required environment variable is unset: {key}")
            return os.environ[key]
        return names[name]

    return re.sub(
        r"\{(python|case_dir|artifact|env:[A-Za-z_][A-Za-z_0-9]*)\}", replacement, value
    )


def command(spec, names):
    if not isinstance(spec, dict):
        raise TypeError("Each command must be an object")
    argv = spec.get("argv")
    overrides = spec.get("env", {})
    if (
        not isinstance(argv, list)
        or not argv
        or not all(isinstance(arg, str) for arg in argv)
    ):
        raise ValueError("Each command needs a nonempty argv array of strings")
    if not isinstance(overrides, dict) or not all(
        isinstance(value, str) for value in overrides.values()
    ):
        raise ValueError("Command environment overrides must be strings")
    env = os.environ | {key: expand(value, names) for key, value in overrides.items()}
    # Both PowerShell hosts receive the exact same resolved native executable.
    args = [expand(arg, names) for arg in argv]
    exe = shutil.which(args[0], path=env.get("PATH"))
    if exe is None:
        raise ValueError(f"Executable not found: {args[0]}")
    if os.name == "nt" and Path(exe).suffix.lower() not in {".exe", ".com"}:
        raise ValueError(f"Use a native executable, not a batch file: {args[0]}")
    return [str(Path(exe).resolve()), *args[1:]], env


def invoke(argv, env, work):
    return subprocess.run(
        argv,
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=TIMEOUT,
        check=False,
    )


def check(result, phase, row):
    row[phase] = result.returncode
    if result.returncode != 0:
        message = result.stderr or result.stdout
        row["status"] = "failed"
        row["phase"] = phase
        row["message"] = message.decode("utf-8", errors="replace").strip()[-800:]
        return False
    return True


def run_mode(case, suite, mode, baseline):
    row = {"mode": mode, "status": "error"}
    if mode in SHELLS and sys.platform != "win32":
        return row | {
            "phase": "setup",
            "message": "PowerShell modes require Windows Python; WSL interop is not supported",
        }, None
    work = suite / mode
    work.mkdir()
    artifact = work / "artifact.json"
    names = {"artifact": str(artifact), "case_dir": str(work), "python": sys.executable}
    phase = "producer"
    try:
        argv, env = command(case["producer"], names)
        if mode == "raw":
            result = invoke(argv, env, work)
            artifact.write_bytes(result.stdout)
        else:
            shell = shutil.which(SHELLS[mode])
            if shell is None:
                return row | {
                    "phase": "setup",
                    "message": f"Shell unavailable: {SHELLS[mode]}",
                }, None
            plan = work / "shell-plan.json"
            plan.write_text(
                json.dumps(
                    {
                        "executable": argv[0],
                        "arguments": argv[1:],
                        "artifact": str(artifact),
                    }
                ),
                encoding="utf-8",
            )
            result = invoke(
                [shell, "-NoProfile", "-NonInteractive", "-Command", SHELL_SCRIPT],
                env | {"ROUNDTRIP_SHELL_PLAN": str(plan)},
                work,
            )
        if not check(result, phase, row):
            return row, None
        phase = "artifact"
        raw = artifact.read_bytes()
        row.update(bytes=len(raw), encoding=encoding_label(raw))
        payload = canonical(raw)
        if baseline is not None and payload != baseline:
            return row | {
                "status": "failed",
                "phase": phase,
                "message": "JSON values differ from raw capture",
            }, payload

        phase = "consumer"
        result = invoke(*command(case[phase], names), work)
        if not check(result, phase, row):
            return row, payload
        if case.get("consumer_stdout_json") and canonical(result.stdout) != payload:
            return row | {
                "status": "failed",
                "phase": phase,
                "message": "Consumer stdout JSON differs from input",
            }, payload

        if "verify" in case:
            phase = "verify"
            result = invoke(*command(case[phase], names), work)
            if not check(result, phase, row):
                return row, payload
            marker = case[phase].get("stdout_contains")
            if marker is not None and marker.encode("utf-8") not in result.stdout:
                return row | {
                    "status": "failed",
                    "phase": phase,
                    "message": "Verifier stdout is missing the expected text",
                }, payload
        return row | {"status": "passed"}, payload
    except (KeyError, TypeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return row | {"phase": phase, "message": str(exc)}, None


def run_suite(case, suite, modes):
    raw, baseline = run_mode(case, suite, "raw", None)
    rows = [raw]
    for mode in dict.fromkeys(modes):
        if baseline is None:
            rows.append(
                {
                    "mode": mode,
                    "status": "blocked",
                    "message": "Raw artifact unavailable",
                }
            )
        else:
            rows.append(run_mode(case, suite, mode, baseline)[0])
    return {"name": case.get("name", "unnamed"), "cases": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path, help="trusted local JSON case definition")
    parser.add_argument(
        "--mode",
        action="append",
        choices=SHELLS,
        help="PowerShell host to include; default: both",
    )
    parser.add_argument(
        "--output-dir", type=Path, help="keep artifacts in a new subfolder here"
    )
    args = parser.parse_args(argv)
    case = json.loads(args.config.read_bytes())
    if not isinstance(case, dict):
        parser.error("config must be a JSON object")
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        suite = Path(
            tempfile.mkdtemp(prefix="roundtrip-", dir=args.output_dir.resolve())
        )
        report = run_suite(case, suite, args.mode or SHELLS)
        report["artifacts"] = str(suite)
    else:
        with tempfile.TemporaryDirectory(prefix="roundtrip-") as tmp:
            report = run_suite(case, Path(tmp), args.mode or SHELLS)
    print(json.dumps(report, indent=2))
    return int(any(row["status"] != "passed" for row in report["cases"]))


if __name__ == "__main__":
    raise SystemExit(main())
