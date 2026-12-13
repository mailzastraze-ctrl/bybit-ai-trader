"""Integrity checks for immutable Bybit history arrays."""
import hashlib
import numpy as np


def array_hash(t, a, funding, aux):
    digest = hashlib.sha256()
    for name, values in [('t', t), ('a', a), ('funding', funding), *sorted(aux.items())]:
        values = np.ascontiguousarray(values)
        digest.update(name.encode() + b'\0' + str(values.dtype).encode() + b'\0')
        digest.update(str(values.shape).encode() + b'\0')
        digest.update(memoryview(values).cast('B'))
    return digest.hexdigest()


def price_mask(a):
    o, h, l, c, v = a.T
    return (np.isfinite(a).all(axis=1) & (np.min(a[:, :4], axis=1) > 0) &
            (h >= np.maximum(o, c)) & (l <= np.minimum(o, c)) & (v >= 0))


def validate(t, a, step, cutoff):
    if len(t) < 1500 or a.shape != (len(t), 5):
        raise ValueError("Недостаточно свечей или нарушен формат OHLCV.")
    if np.any(t % step) or np.any(np.diff(t) != step) or t[-1] + step - 1 != cutoff:
        raise ValueError("Неполная или неверно выровненная история свечей.")
    if not price_mask(a).all():
        raise ValueError("Некорректные OHLCV.")
