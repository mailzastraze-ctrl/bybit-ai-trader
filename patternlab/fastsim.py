"""Exact fast path for Pattern Engine 6.0 discovery (owner, 13.12.2026: «поработать над супер быстрым вычислением»).

The original `engine.simulate` re-evaluates a rule's conditions (`engine.matches`) on every bar several times per block:
once in the direction-event pass, then for every bar of the trade pass, and again for the previous bar in onset mode –
four blocks per rule. Here the rule's signal is computed once per rule over the whole pre-holdout range into a byte
array; the block passes read it. Arithmetic, order of operations, entry/exit/funding/liquidation logic are copied
unchanged from `engine.simulate`, so the metrics are bit-identical (`tests/test_patternlab.py::test_fast_parity`
compares every field on random rules).
"""
import math

import numpy as np
from numba import njit, prange


@njit(cache=True, nogil=True)
def rule_signal(X, Q, c, upto, out):
    """out[i] = engine.matches(X, Q, c, i) for 199 <= i < upto (bars before 200 never match)."""
    for i in range(min(upto, 200)):
        out[i] = 0
    for i in range(200, upto):
        ok = 1
        for k in range(c[1]):
            j = 2 + 3 * k
            x = X[c[j], i]
            q = Q[c[j], c[j + 1]]
            if not np.isfinite(x) or not np.isfinite(q):
                ok = 0
                break
            op = c[j + 2]
            if op == 1:
                if x <= q:
                    ok = 0
                    break
            elif op == 0:
                if x >= q:
                    ok = 0
                    break
            else:
                prev = X[c[j], i - 1]
                if not np.isfinite(prev):
                    ok = 0
                    break
                if op == 2:
                    if not (prev <= q and x > q):
                        ok = 0
                        break
                elif not (prev >= q and x < q):
                    ok = 0
                    break
        out[i] = ok


@njit(cache=True, nogil=True)
def simulate_sig(a, sig, atr, funding, c, start, end, cost, slippage_atr_mult, liq_threshold, baseline_override):
    """engine.simulate(detail=False) with a precomputed signal; baseline_override must be >= 0 (discovery passes it)."""
    n = 0; wins = 0; grosspos = 0.; grossneg = 0.; sm = 0.; logeq = 0.; peak = 0.; dd = 0.; bad = 0; fsum = 0.; events = 0; evwins = 0
    side = c[0]; horizon = c[11]; i = max(start, 200); last = end - 1
    j = i
    while j + horizon < end:
        if sig[j] == 1 and (c[15] == 0 or sig[j - 1] == 0):
            events += 1; evwins += side * (a[j + horizon, 3] / a[j + 1, 0] - 1.) - 2 * cost > 0
            j += horizon
        else:
            j += 1
    while i < last:
        if sig[i] == 0 or (c[15] == 1 and sig[i - 1] == 1) or not np.isfinite(atr[i]) or atr[i] <= 0:
            i += 1; continue
        e = i + 1; z = e + horizon - 1
        if z >= end:
            break
        liquidated = False; entry = a[e, 0]; st = entry - side * atr[i] * c[12] / 100.; tp = entry + side * atr[i] * c[13] / 100.; trail = atr[i] * c[14] / 100.; best = entry; carry = 0.; ex = z; price = a[z, 3]
        fill_slip = slippage_atr_mult * atr[i] / entry
        for j in range(e, z + 1):
            op, hi, lo, cl = a[j, 0], a[j, 1], a[j, 2], a[j, 3]
            carry += side * funding[j] * op / entry
            adverse = lo if side == 1 else hi
            if 1. + side * (op / entry - 1.) - cost * (1. + op / entry) - 2. * fill_slip - carry <= liq_threshold * op / entry:
                ex = j; price = op; liquidated = True; break
            hit_stop = (side == 1 and lo <= st) or (side == -1 and hi >= st)
            probe = st if hit_stop else adverse
            if 1. + side * (probe / entry - 1.) - cost * (1. + probe / entry) - 2. * fill_slip - carry <= liq_threshold * probe / entry:
                if not ((side == 1 and (op <= st or op >= tp)) or (side == -1 and (op >= st or op <= tp))):
                    ex = j; price = probe; liquidated = True; break
            opening_exit = (side == 1 and (op <= st or op >= tp)) or (side == -1 and (op >= st or op <= tp))
            ddpx = op if opening_exit else probe
            ddret = side * (ddpx / entry - 1.) - cost * (1. + ddpx / entry) - 2. * fill_slip - carry
            dd = max(dd, 1. - math.exp(max(-100., logeq + math.log(max(1e-44, 1. + ddret)) - peak)))
            if side == 1:
                if op <= st: price = op; ex = j; break
                if op >= tp: price = tp; ex = j; break
                if lo <= st: price = st; ex = j; break
                if hi >= tp: price = tp; ex = j; break
                best = max(best, hi)
                if trail > 0: st = max(st, best - trail)
            else:
                if op >= st: price = op; ex = j; break
                if op <= tp: price = tp; ex = j; break
                if hi >= st: price = st; ex = j; break
                if lo <= tp: price = tp; ex = j; break
                best = min(best, lo)
                if trail > 0: st = min(st, best + trail)
            markret = side * (cl / entry - 1.) - cost * (1. + cl / entry) - 2. * fill_slip - carry
            peak = max(peak, logeq + math.log(max(1e-44, 1. + markret)))
        ret = side * (price / entry - 1.) - cost * (1. + price / entry) - 2. * fill_slip - carry
        if liquidated or 1. + ret <= liq_threshold * price / entry: ret = -1.
        fsum += carry; sm += ret; n += 1
        if ret > 0: wins += 1; grosspos += ret
        else: grossneg -= ret
        if ret <= -1: bad += 1; logeq = -100.
        else: logeq += math.log1p(ret)
        peak = max(peak, logeq); dd = max(dd, 1. - math.exp(max(-100., logeq - peak)))
        i = ex + 1
        if bad: break
    pf = grosspos / max(grossneg, 1e-12) if n else 0.
    return np.array([n, wins, pf, sm, dd, logeq, bad, fsum, events, evwins, baseline_override])


@njit(cache=True, nogil=True, parallel=True)
def simulate_batch(a, X, Q, atr, funding, C, bounds, cost, slippage_atr_mult, liq_threshold, baseline):
    """Drop-in for discovery.simulate_batch: same output (len(C), 4, 11), one signal pass per rule."""
    out = np.zeros((len(C), 4, 11), np.float64)
    upto = bounds[4]
    for r in prange(len(C)):
        sig = np.empty(upto, np.uint8)
        rule_signal(X, Q, C[r], upto, sig)
        h, side_index = C[r, 11], (C[r, 0] + 1) // 2
        for k in range(4):
            out[r, k] = simulate_sig(a, sig, atr, funding, C[r], bounds[k], bounds[k + 1], cost,
                                     slippage_atr_mult, liq_threshold, baseline[k, h, side_index])
    return out


@njit(cache=True, nogil=True, parallel=True)
def simulate_blocks(a, X, Q, atr, funding, C, idx, cost, slippage_atr_mult, liq_threshold):
    """Owner objective (13.12.2026): every 3-month block of the history up to idx[-1], one signal pass per rule.
    idx: increasing bar indices of block boundaries. Output (len(C), len(idx) - 1, 11) in engine.simulate's layout."""
    nb = len(idx) - 1
    out = np.zeros((len(C), nb, 11), np.float64)
    upto = idx[nb]
    for r in prange(len(C)):
        sig = np.empty(upto, np.uint8)
        rule_signal(X, Q, C[r], upto, sig)
        for k in range(nb):
            out[r, k] = simulate_sig(a, sig, atr, funding, C[r], idx[k], idx[k + 1], cost,
                                     slippage_atr_mult, liq_threshold, 0.0)
    return out
