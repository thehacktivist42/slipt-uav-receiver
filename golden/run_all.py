"""run_all.py -- regenerate every ROM file, test vector and result in this folder (about 2 minutes)."""
import subprocess
import sys

for script in ["lut_gen.py", "ctrl_model.py", "dp_model.py", "chain_model.py"]:
    print(f"\n===== {script} =====", flush=True)
    subprocess.run([sys.executable, script], check=True)
