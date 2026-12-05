"""The scoreboard process loads OpenBLAS on the Haswell kernel, one thread."""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_scoreboard_entry_restarts_onto_haswell_and_one_thread(tmp_path):
    env = os.environ.copy()
    env.pop("OPENBLAS_CORETYPE", None)
    env["OPENBLAS_NUM_THREADS"] = "4"
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    script = tmp_path / "probe.py"
    script.write_text(textwrap.dedent("""
        import os
        import threadpoolctl
        import backtest.run_scoreboard
        info = threadpoolctl.threadpool_info()
        threads = sorted({row["num_threads"] for row in info if row.get("internal_api") == "openblas"})
        print(os.environ["OPENBLAS_CORETYPE"])
        print(os.environ["OPENBLAS_NUM_THREADS"])
        print(",".join(str(n) for n in threads))
    """))
    result = subprocess.run(
        [sys.executable, str(script)],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    core, threads, pools = result.stdout.strip().splitlines()
    assert core == "Haswell"
    assert threads == "1"
    assert pools == "1"
