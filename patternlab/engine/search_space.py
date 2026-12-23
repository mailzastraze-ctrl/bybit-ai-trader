"""Structured entry recipes and exploration across indicator/exit configurations."""
from collections import defaultdict
import re

from indicators import CHANNEL_WINDOWS, EMA_PAIRS, EMA_WINDOWS, FLOW_WINDOWS, MACD_SETS, OSC_WINDOWS, STOCH_SETS

SEARCH_HORIZONS = (2, 3, 4, 5, 6, 8, 10, 12, 16, 18, 24, 30, 36, 48, 60, 72, 96)
STOP_ATR = (65, 80, 100, 125, 150, 175, 200, 250, 300, 400)
TAKE_ATR = (100, 125, 150, 200, 250, 300, 350, 450, 550, 700)
TRAIL_ATR = (0, 0, 0, 80, 100, 125, 150, 200, 275, 350, 500)
EXITS = (
    (6, 125, 200, 0), (3, 80, 150, 0), (10, 150, 250, 0), (4, 100, 175, 80),
    (16, 175, 350, 0), (8, 125, 250, 125), (24, 200, 400, 175), (5, 125, 200, 0),
    (36, 250, 500, 250), (12, 200, 350, 200), (60, 300, 600, 350), (18, 175, 350, 0),
)


def rule(side, cond, h, sl, tp, trail, onset):
    atoms = sorted(set(cond))[:3]
    return [side, len(atoms), *[v for atom in atoms for v in atom], *([0] * (9 - len(atoms) * 3)),
            h, sl, tp, trail, onset]


def seeds(research):
    available = {research.names[index]: index for index in research.allowed}
    buckets = defaultdict(list)

    def add(bucket, side, *conditions, onset=0):
        atoms = []
        for name, q, op in conditions:
            index = available.get(name)
            if index is None:
                return
            atoms.append((index, q, op))
        buckets[bucket].append((side, atoms, onset))

    for side in (1, -1):
        up = side == 1
        state, cross = (1, 2) if up else (0, 3)
        opposite = 1 - state
        low, high = ((2, 8) if up else (8, 2))
        for n in (3, 6, 12, 24, 48, 96, *OSC_WINDOWS):
            for q in (low, 3 if up else 7):
                add("Oscillators", side, (f"RSI {n}", q, cross))
                add("Reversion with trend", side, (f"RSI {n}", q, cross), ("EMA spread 9/34", 11, state))
            add("Momentum", side, (f"RSI {n}", high, cross))
            add("Fast pullback", side, (f"RSI {n}", 4 if up else 6, opposite),
                ("EMA spread 5/21", 11, state))
            add("Oscillator state", side, (f"RSI {n}", low, opposite))
            add("Reversion", side, (f"zscore {n}", low, cross))
            add("Reversion", side, (f"bollinger position {n}", low, opposite), ("volatility regime 24", 7, 0), onset=1)
        for n in (*EMA_WINDOWS, 12, 24, 48):
            add("Trend", side, (f"EMA distance {n}", 11, cross))
            add("Momentum", side, (f"ROC ATR {n}", high, state), (f"EMA slope {n}", 11, state), onset=1)
        for f, s in EMA_PAIRS:
            add("Trend", side, (f"EMA spread {f}/{s}", 11, cross))
            add("Trend state", side, (f"EMA spread {f}/{s}", 11, state),
                ("volatility regime 24", 7, 0))
            add("Reversion with trend", side, (f"EMA spread {f}/{s}", 11, state), ("RSI 14", low, cross))
        for f, s, n in ((12, 26, 9), *MACD_SETS):
            histogram, line = f"MACD histogram {f}/{s}/{n}", f"MACD {f}/{s}"
            add("MACD", side, (histogram, 11, cross))
            add("MACD", side, (histogram, 11, cross), (line, 11, state))
            add("MACD", side, (line, 11, cross), (histogram, 11, state))
        for n, smooth in STOCH_SETS:
            add("Oscillators", side, (f"Stochastic spread {n}/{smooth}", 11, cross), (f"Stochastic K {n}", low, opposite))
            add("Oscillators", side, (f"Stochastic K {n}", low, cross))
        for n in (6, 12, 24, 48, 96):
            feature = f"breakout {'high' if up else 'low'} {n}"
            add("Breakout", side, (feature, 11, cross))
            add("Breakout", side, (feature, 11, cross), ("volume ratio 24", 6, 1))
            add("Momentum", side, (f"return {n}", high, cross))
        for n in CHANNEL_WINDOWS:
            feature = f"Donchian position {n}"
            add("Compression", side, (feature, high, cross), (f"Donchian width {n}", 4, 0))
            add("Channels", side, (feature, high, cross), ("volatility regime 24", 5, 1))
        for n in FLOW_WINDOWS:
            add("Volume", side, (f"MFI {n}", low, cross))
            add("Flow state", side, (f"CMF {n}", 11, state), ("return 3", 5, opposite))
            add("Volume", side, (f"CMF {n}", 11, cross), (f"Volume pressure {n}", 11, state))
        for n in (8, 13, 21, 34, 55):
            add("Trend", side, (f"Directional efficiency {n}", high, cross), ("volatility regime 24", 7, 0))
            add("Regime pullback", side, (f"Directional efficiency {n}", 11, state), ("zscore 12", 4 if up else 6, opposite))
    # Round-robin families and directions, then rotate the initial exit pair by
    # rule index so even a short search tests several trade management styles.
    recipes = []
    for i in range(max(map(len, buckets.values()), default=0)):
        for group in buckets.values():
            if i < len(group):
                recipes.append(group[i])
    for j in range(len(EXITS)):
        for i, (side, atoms, onset) in enumerate(recipes):
            yield rule(side, atoms, *EXITS[(i + j) % len(EXITS)], onset)



def tail_seeds(research):
    """Symmetric shock continuation and reversal, calibrated on training quantiles."""
    available = {research.names[index]: index for index in research.allowed}
    for hold, stop, take in ((6, 175, 350), (12, 200, 450), (24, 250, 550)):
        for period in (3, 6, 12):
            index = available.get(f"return {period}")
            if index is None:
                continue
            for quantile in (10, 9):
                for direction in (1, -1):
                    q = quantile if direction == 1 else 10 - quantile
                    condition = (index, q, 2 if direction == 1 else 3)
                    for side in (direction, -direction):
                        yield rule(side, [condition], hold, stop, take, 0, 0)


def feature_group(name):
    return "GP" if name.startswith("GP:") else re.sub(r" [\d/]+$", "", name)


class Explorer:
    def __init__(self, names, allowed, parents):
        self.families = defaultdict(list)
        self.group_for = {}
        for i in allowed:
            family = feature_group(names[i])
            self.families[family].append(i)
            self.group_for[i] = family
        self.groups = tuple(self.families)
        if not self.groups:
            raise ValueError("Для этого фильтра нет признаков с достаточным покрытием.")
        buckets = defaultdict(list)
        for p in parents:
            if len(p) == 16 and 1 <= p[1] <= 3 and all(p[2 + j * 3] in self.group_for for j in range(p[1])):
                key = (p[0], self.group_for[p[2]])
                buckets[key].append(p)
        self.parents = tuple(buckets.values())

    def atom(self, rng):
        family = self.families[rng.choice(self.groups)]
        feature = rng.choice(family)
        q = rng.choice((1, 2, 3, 4, 5, 6, 7, 8, 9, rng.randrange(12)))
        op = rng.choice((0, 1, 2, 3))
        return feature, q, op

    def propose(self, rng):
        if not self.parents or rng.random() < .43:
            return rule(rng.choice((-1, 1)), [self.atom(rng) for _ in range(rng.choice((1, 1, 2, 2, 3)))],
                        rng.choice(SEARCH_HORIZONS), rng.choice(STOP_ATR), rng.choice(TAKE_ATR),
                        rng.choice(TRAIL_ATR), rng.randrange(2))
        p = rng.choice(rng.choice(self.parents))
        atoms = [tuple(p[j:j + 3]) for j in range(2, 2 + p[1] * 3, 3)]
        side, h, sl, tp, trail, onset = p[0], *p[11:]
        idx = rng.randrange(len(atoms))
        f, q, op = atoms[idx]
        action = rng.randrange(10)
        if action == 0:
            side *= -1
            atoms = [(f, q, op ^ 1) for f, q, op in atoms]
        elif action == 1:
            atoms[idx] = self.atom(rng)
        elif action == 2:
            atoms[idx] = (rng.choice(self.families[self.group_for[f]]), q, op)
        elif action == 3:
            atoms[idx] = (f, rng.choice((11, max(0, min(10, q + rng.choice((-2, -1, 1, 2)))))), op)
        elif action == 4:
            atoms[idx] = (f, q, op ^ 2)
        elif action == 5:
            if len(atoms) >= 3 or (len(atoms) > 1 and rng.random() < .4):
                atoms.pop(idx)
            else:
                atoms.append(self.atom(rng))
        elif action == 6:
            donor = rng.choice(rng.choice(self.parents))
            i = 2 + 3 * rng.randrange(donor[1])
            atoms[idx] = tuple(donor[i:i + 3])
        elif action == 7:
            onset ^= 1
        else:
            exit_values = [h, sl, tp, trail]
            j = rng.randrange(4)
            exit_values[j] = rng.choice((SEARCH_HORIZONS, STOP_ATR, TAKE_ATR, TRAIL_ATR)[j])
            h, sl, tp, trail = exit_values
        return rule(side, atoms, h, sl, tp, trail, onset)
