"""Emit a synthetic JSON document containing a non-ASCII value."""

import json

print(
    json.dumps({"message": "行情样本", "ids": ["000001", "000002"]}, ensure_ascii=True)
)
