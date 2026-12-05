"""Pin the BLAS before any test imports NumPy.

CI and a local rebuild must use one OpenBLAS kernel. SkylakeX and Haswell
kernels round a few curve fits differently, and that moves board cells.
"""

import os

os.environ.setdefault("OPENBLAS_CORETYPE", "Haswell")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")
