import codecs
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from normalize_json import convert, normalize
from roundtrip import run_mode


class NormalizeJsonTest(unittest.TestCase):
    @unittest.skipUnless(
        sys.platform == "win32" and shutil.which("powershell.exe"),
        "requires Windows Python and Windows PowerShell",
    )
    def test_real_windows_powershell_artifact_round_trip(self):
        config = {
            "producer": {
                "argv": [
                    "{python}",
                    str(Path(__file__).with_name("emit_fixture.py").resolve()),
                ]
            },
            "consumer": {"argv": ["{python}", "-m", "json.tool", "{artifact}"]},
            "consumer_stdout_json": True,
        }
        with tempfile.TemporaryDirectory(prefix="roundtrip path ") as directory:
            root = Path(directory)
            report, _ = run_mode(config, root, "ps51", None)
            self.assertEqual(report.get("encoding"), "UTF-16LE BOM", report)
            source = root / "ps51" / "artifact.json"
            destination = root / "snapshot-utf8.json"
            convert(source, destination)
            result = subprocess.run(
                [sys.executable, "-m", "json.tool", str(destination)],
                capture_output=True,
                check=True,
            )
            self.assertEqual(json.loads(result.stdout)["ids"], ["000001", "000002"])
            self.assertEqual(
                destination.read_bytes(),
                source.read_bytes().decode("utf-16").encode("utf-8"),
            )

    def test_preserves_text_exactly_across_four_encodings(self):
        text = '{"说明": "快照", "code": "000123", "n": 9007199254740993, "f": 1.2300e+99}\r\n'
        expected = text.encode("utf-8")
        inputs = (
            expected,
            codecs.BOM_UTF8 + expected,
            codecs.BOM_UTF16_LE + text.encode("utf-16le"),
            codecs.BOM_UTF16_BE + text.encode("utf-16be"),
        )
        for raw in inputs:
            with self.subTest(raw=raw[:8]):
                self.assertEqual(normalize(raw), expected)

    def test_rejects_invalid_or_ambiguous_inputs(self):
        inputs = (
            b'{"missing":',
            b'{"dup": 1, "dup": 2}',
            b'{"n": NaN}',
            b"\xff",
            codecs.BOM_UTF32_LE + "{}".encode("utf-32le"),
            "{}".encode("utf-16le"),
        )
        for raw in inputs:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                normalize(raw)

    def test_invalid_input_creates_no_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            source, destination = (
                Path(directory) / name for name in ("legacy.json", "new.json")
            )
            source.write_bytes(b"not JSON")
            with self.assertRaises(ValueError):
                convert(source, destination)
            self.assertFalse(destination.exists())

    def test_writes_new_file_without_overwriting_existing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            source, destination = (
                Path(directory) / name for name in ("legacy.json", "new.json")
            )
            original = codecs.BOM_UTF16_LE + "{}\r\n".encode("utf-16le")
            source.write_bytes(original)
            convert(source, destination)
            self.assertEqual(destination.read_bytes(), b"{}\r\n")
            for target in (source, destination):
                with self.subTest(target=target), self.assertRaises(FileExistsError):
                    convert(source, target)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(destination.read_bytes(), b"{}\r\n")
