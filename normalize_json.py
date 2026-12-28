"""Convert a UTF-8 or BOM-marked UTF-16 JSON file to UTF-8 without a BOM."""

import argparse
import codecs
import json
from pathlib import Path


def normalize(raw: bytes) -> bytes:
    if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        raise ValueError("UTF-32 is not supported; expected UTF-8 or BOM-marked UTF-16")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        text = raw.decode("utf-16")
    else:
        text = raw.decode("utf-8-sig")

    def reject_constant(value: str) -> None:
        raise ValueError(f"Invalid JSON constant: {value}")

    def unique_object(pairs: list[tuple]) -> dict:
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key!r}")
            result[key] = value
        return result

    # Validate without rounding large values; write the original text, not a re-serialization.
    json.loads(
        text,
        parse_constant=reject_constant,
        parse_int=str,
        parse_float=str,
        object_pairs_hook=unique_object,
    )
    return text.encode("utf-8")


def convert(source: Path, destination: Path) -> None:
    data = normalize(source.read_bytes())
    with destination.open("xb") as output:
        output.write(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument(
        "destination",
        type=Path,
        help="new output file; existing files are never overwritten",
    )
    args = parser.parse_args()
    try:
        convert(args.source, args.destination)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"normalize-json: {exc}\n")


if __name__ == "__main__":
    main()
