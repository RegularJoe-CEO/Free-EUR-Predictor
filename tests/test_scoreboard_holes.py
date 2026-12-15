"""A deleted scoreboard, and publish(), both come back as the same file.

Oil is rebuilt. The other gas and water plays are copied. SCOOP gas is
rescored and its pre-adoption errors stay in gas_errors.csv. Neither path
may change a byte of the published board.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_CORETYPE", "Haswell")
os.environ.setdefault("NPY_DISABLE_CPU_FEATURES", "AVX512_SPR,AVX512_ICL,X86_V4")

from pathlib import Path


def _other_plays(text):
    lines = text.splitlines()
    play_at = lines[0].split(",").index("play")
    kept = [lines[0]]
    for line in lines[1:]:
        parts = line.split(",")
        if len(parts) > play_at and parts[play_at] == "scoop_stack":
            continue
        kept.append(line)
    body = "\n".join(kept)
    if text.endswith("\n"):
        body += "\n"
    return body


def test_deleted_scoreboard_and_publish_reproduce_the_board():
    from backtest.flow_regime import ADOPTION_PATH, publish
    from backtest.run_scoreboard import REPORT_PATH, RESULTS_DIR, main

    board = RESULTS_DIR / "scoreboard.csv"
    gas = RESULTS_DIR / "gas_errors.csv"
    oil = RESULTS_DIR / "well_errors.csv"
    original = board.read_bytes()
    gas_before = gas.read_bytes()
    protected = {
        oil: oil.read_bytes(),
        REPORT_PATH: REPORT_PATH.read_bytes(),
        ADOPTION_PATH: ADOPTION_PATH.read_bytes(),
    }
    board.unlink()
    try:
        main()
        rebuilt = board.read_bytes()
        if rebuilt != original:
            Path("/tmp/scoreboard-rebuilt.csv").write_bytes(rebuilt)
        assert rebuilt == original
        # The oil rebuild rewrites these and has to leave them alone. publish()
        # refreshes the flow section afterwards; that is restored below.
        assert oil.read_bytes() == protected[oil]
        assert REPORT_PATH.read_bytes() == protected[REPORT_PATH]
        assert _other_plays(gas.read_text()) == _other_plays(gas_before.decode())
        assert gas.read_bytes() == gas_before
        gas_after_rebuild = gas.read_bytes()
        publish()
        published = board.read_bytes()
        if published != original:
            Path("/tmp/scoreboard-published.csv").write_bytes(published)
        assert published == original
        assert gas.read_bytes() == gas_after_rebuild
    finally:
        for path, data in protected.items():
            if not path.exists() or path.read_bytes() != data:
                path.write_bytes(data)
        if not board.exists() or board.read_bytes() != original:
            board.write_bytes(original)
