# PowerShell JSON Round-trip

Repair JSON snapshots that a CLI cannot import after PowerShell redirection. For CLI maintainers, the accompanying harness also runs the same producer through direct byte capture, Windows PowerShell 5.1, and PowerShell 7, and feeds the untouched files back to a consumer. Its report distinguishes generation failure, changed JSON values, and consumer failure.

These source scripts use only the Python standard library. Use trusted local fixture definitions: the harness executes the commands in the config. Use synthetic data; retained artifacts and diagnostic output are not redacted.

## Repair an existing JSON snapshot

If a consumer expects UTF-8, convert the file before importing it:

```powershell
python normalize_json.py legacy-snapshot.json snapshot-utf8.json
python -m json.tool snapshot-utf8.json
```

The adapter validates UTF-8 (with or without a BOM) and BOM-marked UTF-16 before writing a **new** file. It changes only the encoding and BOM, preserving the exact decoded text, including whitespace, numeric literals, and zero-padded strings. It rejects malformed JSON, duplicate keys, and unsupported encodings; it never overwrites an existing file. It cannot fix characters that were already corrupted before the snapshot was written. It expects one JSON document, not CSV or JSON Lines.

## Try the independent example

Use native Windows Python 3.10 or newer for the PowerShell test harness. Run these commands from this directory in PowerShell:

```powershell
$env:ROUNDTRIP_ROOT = (Get-Location).Path
python roundtrip.py json-tool.json
python -m unittest -v
```

On CPython 3.13.7, raw bytes and PowerShell 7 passed; Windows PowerShell 5.1 generated UTF-16LE with a BOM and `json.tool` rejected it. This is an observed input compatibility difference, not a claim that CPython promises to accept every encoding. The demo intentionally exits 1 when any requested case fails. Use `--mode ps51` or `--mode ps7` for one shell plus the raw control. Missing requested shells produce errors, not passes. Use `--output-dir` to keep artifacts in a new subdirectory.

The converter also runs on Linux and WSL. Run the PowerShell harness from Windows Python: a visible `powershell.exe` on WSL's `PATH` does not make Linux paths usable by that executable.

## Local compatibility evidence

Tested with CPython 3.13.7, Windows PowerShell 5.1.26100.10248 and PowerShell 7.7.0. Both CLI configs ran against the same harness:

| Consumer | Raw bytes | PowerShell 5.1 | PowerShell 7.7 |
| --- | --- | --- | --- |
| pipx `0804e40` | Restored | Rejected JSON | Restored |
| pipx `0f2463d` ([PR #2806](https://github.com/pypa/pipx/pull/2806)) | Restored | Restored | Restored |
| `python -m json.tool` | Read | Rejected encoding | Read |

The restore check found the fixture package in the destination home. After converting the legacy snapshot to UTF-8, unpatched pipx also restored the package and `json.tool` accepted the converted independent fixture. The harness fixture uses JSON escapes for non-ASCII characters; compatibility with arbitrary legacy code pages and shell quoting is outside its tested coverage.

## Point it at another CLI

Copy `json-tool.json` and set `producer.argv` and `consumer.argv`. The producer writes JSON to stdout. The consumer gets the original file as `{artifact}`. To check something stronger than exit code, set `consumer_stdout_json` to compare the consumer's output to the input, or define a separate `verify` command. `pipx.json` uses a separate check that the expected package actually exists in the restored environment.

Command arrays call native executables. They are not shell command strings and do not accept pipelines, scripts, or metacharacters as shell operators. Arguments go through each shell's native command handling during redirection; this prototype does not claim to normalize quoting differences. Placeholders: `{python}` is the interpreter running the harness; `{case_dir}` is a new directory for one run; `{artifact}` is its output JSON path; `{env:NAME}` reads a required environment variable.

For the pipx case, set `ROUNDTRIP_PIPX_SOURCE` to an isolated pipx home containing `pycowsay` 0.0.0.2 installed from a local wheel with the `uv` backend. Keep that wheel available and `uv` on `PATH`, then run `python roundtrip.py pipx.json` using the interpreter with the target pipx installed. The example restores into separate temporary homes with `uv` offline; no global install is performed.

MIT licensed.
