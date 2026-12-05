"""Pin the BLAS before any test imports NumPy.

CI and a local rebuild must use one OpenBLAS kernel. SkylakeX and Haswell
kernels round a few curve fits differently, and that moves board cells.
"""

import os

# Set before pytest imports NumPy. OpenBLAS reads these at library load.
os.environ["OPENBLAS_CORETYPE"] = "Haswell"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"
