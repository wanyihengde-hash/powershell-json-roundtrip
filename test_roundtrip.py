import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import roundtrip


def python_command(code):
    return {"argv": ["{python}", "-c", code]}


def case():
    return {
        "producer": python_command('print(\'{"id": "000001"}\')'),
        "consumer": {"argv": ["{python}", "-m", "json.tool", "{artifact}"]},
        "consumer_stdout_json": True,
    }


class RoundtripTest(unittest.TestCase):
    def test_utf16_and_raw_capture_have_same_json_values(self):
        value = {"id": "000001", "message": "行情样本"}
        raw = json.dumps(value).encode("utf-8")
        legacy = json.dumps(value, ensure_ascii=False).encode("utf-16")
        self.assertEqual(roundtrip.canonical(raw), roundtrip.canonical(legacy))
        self.assertEqual(roundtrip.encoding_label(legacy), "UTF-16LE BOM")

    def test_canonical_does_not_hide_lost_leading_zeroes(self):
        self.assertNotEqual(
            roundtrip.canonical(b'{"id":"000001"}'), roundtrip.canonical(b'{"id":1}')
        )

    def test_ambiguous_json_is_not_reported_as_success(self):
        for raw in (b'{"id":1,"id":2}', b'{"id":NaN}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                roundtrip.canonical(raw)

    def test_raw_case_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            row, artifact = roundtrip.run_mode(case(), Path(tmp), "raw", None)
        self.assertEqual(row["status"], "passed", row)
        self.assertEqual(artifact, '{"id":"000001"}')

    def test_bad_consumer_output_fails_even_with_exit_zero(self):
        spec = case() | {"consumer": python_command("print('{\"id\": 1}')")}
        with tempfile.TemporaryDirectory() as tmp:
            row, _ = roundtrip.run_mode(spec, Path(tmp), "raw", None)
        self.assertEqual(
            (row["status"], row["phase"], row["consumer"]), ("failed", "consumer", 0)
        )

    def test_verifier_can_catch_no_op_success(self):
        spec = case() | {
            "verify": python_command("print('none installed')")
            | {"stdout_contains": "demo 1.0"}
        }
        with tempfile.TemporaryDirectory() as tmp:
            row, _ = roundtrip.run_mode(spec, Path(tmp), "raw", None)
        self.assertEqual(
            (row["status"], row["phase"], row["verify"]), ("failed", "verify", 0)
        )

    def test_missing_shell_is_not_silently_counted_as_a_pass(self):
        real_which = roundtrip.shutil.which

        def which(exe, **kwargs):
            return None if exe == "powershell.exe" else real_which(exe, **kwargs)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(roundtrip.shutil, "which", which),
        ):
            report = roundtrip.run_suite(case(), Path(tmp), ["ps51"])
        self.assertEqual(
            [row["status"] for row in report["cases"]], ["passed", "error"]
        )

    def test_non_windows_python_does_not_launch_powershell_via_interop(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(roundtrip.sys, "platform", "linux"),
            patch.object(roundtrip, "command") as command,
        ):
            row, payload = roundtrip.run_mode(case(), Path(tmp), "ps51", None)
        command.assert_not_called()
        self.assertIsNone(payload)
        self.assertEqual((row["status"], row["phase"]), ("error", "setup"))
        self.assertIn("Windows Python", row["message"])


if __name__ == "__main__":
    unittest.main()
