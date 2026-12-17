"""Kept so that ``python tools/prepare_mimiciv.py`` keeps working in a checkout.

The preparation lives in the package (``ehr2trace.prepare.mimiciv``) so that an
installed wheel can run it as ``ehr2trace prepare mimiciv``; the arguments are the same.
"""

from ehr2trace.prepare.mimiciv import main

if __name__ == "__main__":
    main()
