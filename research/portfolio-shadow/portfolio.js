const HOUR = 3600000;

function correlation(a, b) {
  let sx = 0, sy = 0, xx = 0, yy = 0, xy = 0;
  for (let i = 0; i < a.length; i++) {
    const x = a[i], y = b[i];
    sx += x;
    sy += y;
    xx += x * x;
    yy += y * y;
    xy += x * y;
  }
  const n = a.length;
  const denominator = Math.sqrt((xx - sx * sx / n) * (yy - sy * sy / n));
  return denominator > 0 ? (xy - sx * sy / n) / denominator : null;
}

function select(calibration, max = 25) {
  const selected = [];
  for (const candidate of calibration) {
    if (selected.some(other => {
      if (other.recipe.pair === candidate.recipe.pair) return true;
      const value = correlation(candidate.returns, other.returns);
      return value === null || Math.abs(value) > .65;
    })) continue;
    selected.push(candidate);
    if (selected.length === max) break;
  }
  return selected;
}

function hourlyReturns(sim) {
  const stride = HOUR / sim.step;
  const returns = [];
  for (let i = stride; i < sim.eq.length; i += stride) {
    const prior = sim.eq[i - stride];
    returns.push(prior > 0 ? sim.eq[i] / prior - 1 : 0);
  }
  return returns;
}

module.exports = {select, hourlyReturns};
