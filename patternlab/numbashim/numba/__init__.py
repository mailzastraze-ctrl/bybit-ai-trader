# Test stand-in when numba is not installed (tests/test_patternlab.py): njit -> plain Python, prange -> range.
def njit(*a, **k):
    if a and callable(a[0]) and len(a) == 1 and not k:
        return a[0]
    return lambda f: f
prange = range
def set_num_threads(n): pass
class config: NUMBA_NUM_THREADS = 2
