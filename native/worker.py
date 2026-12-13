"""Fixed isolated worker, no imports from the workspace or command interpreter."""

import hashlib
import json
import sys

if __name__ == "__main__":
    digest = hashlib.sha256()
    for line in sys.stdin.buffer:
        data = json.loads(line).encode("utf-8")
        if sys.argv[1] == "sha256":
            digest.update(data)
            result = digest.hexdigest()
        elif sys.argv[1] == "json":
            try:
                json.loads(data)
                result = "accepted"
            except (ValueError, RecursionError):
                result = "rejected"
        else:
            raise SystemExit(2)
        print(result, flush=True)
