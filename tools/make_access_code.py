"""Make a new work access code for ToDo It.

    python tools/make_access_code.py

Prints the code to hand out and the line to add to ACCESS_HASHES in todoit/core/licensing.py.
To retire a code, delete its line there and ship an update.
"""
import hashlib
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from todoit.core.licensing import ACCESS_SALT  # noqa: E402

A = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
code = "-".join("".join(secrets.choice(A) for _ in range(4)) for _ in range(3))
h = hashlib.sha256((ACCESS_SALT + code.replace("-", "")).encode()).hexdigest()
print("Code to give out: ", code)
print("Add to ACCESS_HASHES:", f'"{h}",')
