"""Read-only provenance audit of an explicitly supplied PCB.tcl source."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    args = parser.parse_args()
    path = Path(args.source).expanduser().resolve(strict=True)
    data = path.read_bytes()
    text = data.decode("utf-8-sig")
    procedures = re.findall(r"^proc\s+(\S+)\s", text, re.M)
    print(json.dumps({"filename": path.name, "sha256": hashlib.sha256(data).hexdigest(),
                      "procedure_count": len(procedures), "procedures": procedures}, ensure_ascii=False))


if __name__ == "__main__":
    main()
