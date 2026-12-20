"""Merge two pip --target folders (arm64, x86_64) into one with universal binaries (lipo)."""
import filecmp
import shutil
import subprocess
import sys
from pathlib import Path

arm, intel, out = (Path(p) for p in sys.argv[1:4])
shutil.copytree(arm, out)
merged = 0
for f in out.rglob("*"):
    if f.suffix not in (".so", ".dylib") or not f.is_file():
        continue
    twin = intel / f.relative_to(out)
    if not twin.exists():
        sys.exit(f"no Intel build of {f.relative_to(out)}")
    if filecmp.cmp(f, twin, shallow=False):
        continue
    archs = lambda p: set(subprocess.run(["lipo", "-archs", str(p)], capture_output=True, text=True, check=True).stdout.split())
    have, other = archs(f), archs(twin)
    if {"x86_64", "arm64"} <= have:  # already universal (a universal2 wheel)
        continue
    if {"x86_64", "arm64"} <= other:  # the Intel side got the universal2 wheel: use that one
        shutil.copy2(twin, f)
        continue
    if other <= have:
        sys.exit(f"{f.relative_to(out)}: no Intel code to add")
    tmp = f.with_suffix(f.suffix + ".universal")
    subprocess.run(["lipo", "-create", str(f), str(twin), "-output", str(tmp)], check=True)
    tmp.replace(f)
    merged += 1
print(f"merged {merged} binary modules into universal binaries")
