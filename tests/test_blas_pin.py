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
    env.pop("NPY_DISABLE_CPU_FEATURES", None)
    env["OPENBLAS_NUM_THREADS"] = "4"
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    script = tmp_path / "probe.py"
    script.write_text(textwrap.dedent("""
        import os
        import threadpoolctl
        import backtest.run_scoreboard
        from numpy._core._multiarray_umath import __cpu_dispatch__, __cpu_features__
        info = threadpoolctl.threadpool_info()
        threads = sorted({row["num_threads"] for row in info if row.get("internal_api") == "openblas"})
        enabled = [feat for feat in __cpu_dispatch__ if __cpu_features__[feat]]
        print(os.environ["OPENBLAS_CORETYPE"])
        print(os.environ["OPENBLAS_NUM_THREADS"])
        print(os.environ["NPY_DISABLE_CPU_FEATURES"])
        print(",".join(str(n) for n in threads))
        print(",".join(enabled))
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
    core, threads, disabled, pools, enabled = result.stdout.strip().splitlines()
    assert core == "Haswell"
    assert threads == "1"
    assert disabled == "AVX512_SPR,AVX512_ICL,X86_V4"
    assert pools == "1"
    assert enabled == "X86_V3"
