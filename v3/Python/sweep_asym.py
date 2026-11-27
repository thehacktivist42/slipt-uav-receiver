"""Pick the asymmetric-loss weight on VALIDATION flights (never on test),
then retrain the final model with the winning value on the full data.

Each trial overwrites results/snn_*.pt, so this script ALWAYS finishes by
retraining with the best value -- the models left in results/ are the final ones.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

LOG = Path(__file__).resolve().parent.parent / "results" / os.environ.get("SNN_TAG", "") / "train_log.txt"

best = None
for a in (1, 10, 100, 300, 1000, 3000):
    out = subprocess.run([sys.executable, "train_snn.py", "--asym", str(a), "--max_train", "60000",
                          "--max_val", "20000", "--seeds", "2"], capture_output=True, text=True).stdout
    line = [l for l in out.splitlines() if l.startswith("VALIDATION QAT")][0]
    u = float(re.search(r"utility ([-\d.]+)", line).group(1))
    print(f"asym {a:4}: {line}", flush=True)
    if best is None or u > best[1]:
        best = (a, u)
print(f"best asym on validation: {best[0]} -- retraining the final model on all data ...", flush=True)
out = subprocess.run([sys.executable, "train_snn.py", "--max_train", "0", "--max_val", "0", "--asym", str(best[0])],
                     capture_output=True, text=True).stdout
LOG.parent.mkdir(parents=True, exist_ok=True)
LOG.write_text(out)
print("\n".join(l for l in out.splitlines() if l.startswith("VALIDATION")))
print("final model saved in results/. Next: python quantize.py && python verify_golden.py && python benchmark.py")
