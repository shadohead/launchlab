"""Check the RC identity and keep offline training dependencies out of the sketch."""
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "scripts"))
from local_firmware import release_identity

identity = release_identity()
assert identity["analysis_version"] == "2.0-beta.1"
sketch_versions = re.findall(r'static constexpr char VERSION\[\] = "([^"]+)";',
                             (root / "firmware/LaunchLabMini/LaunchLabMini.ino").read_text(encoding="utf-8"))
assert len(sketch_versions) == 3 and identity["runtime"] == sketch_versions[1], (identity["runtime"], sketch_versions)
assert identity["runtime"].endswith("-sticks3-songs-pm")
assert len(identity["runtime"].encode()) < 32  # USB backup runtime field.

sketch = root / "firmware/LaunchLabMini"
pending = [sketch / "LaunchLabMini.ino"]
visited = set()
while pending:
    path = pending.pop().resolve()
    if path in visited:
        continue
    visited.add(path)
    source = path.read_text(encoding="utf-8")
    for include in re.findall(r'^\s*#include\s+"([^"]+)"', source, re.MULTILINE):
        dependency = (path.parent / include).resolve()
        if not dependency.is_file():
            continue  # External library headers are checked by the firmware build.
        assert dependency.is_relative_to(root / "firmware/LaunchLabMini") or dependency.is_relative_to(
            root / "firmware/LaunchLabRpm"
        ), f"Offline dependency reached the default sketch: {dependency}"
        pending.append(dependency)

names = {path.name for path in visited}
assert {"fixed_riccati.h", "spin_law.h", "spin_forecast.h", "firmware_version.h"} <= names
# The forecast of 0.21.0 to 0.22.2 is kept for scoring only (firmware/tools/spin_forecast/score.py).
earlier = {path.name for path in (root / "firmware/tools/spin_forecast/rc5").glob("*.h")}
assert "audio_finish_weights.h" in earlier and not earlier & names, earlier & names
assert not any("candidate" in name or "offline" in name for name in names)
print("PASS: Analysis RC identity (the sketch's PM runtime), current predictor, and offline model isolation")
