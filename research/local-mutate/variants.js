const crypto = require('node:crypto');
const E = require('../../screener/engine');

function variants(recipe) {
  const model = E.getBuiltin(recipe.strategy);
  if (!model) return [];
  const base = E.paramsWithDefaults(model, recipe.params);
  const out = new Map();
  function add(params, exits, change) {
    const fingerprint = JSON.stringify([recipe.pair, recipe.timeframe, recipe.strategy, params, exits]);
    const id = 'local-' + crypto.createHash('sha256').update(fingerprint).digest('hex').slice(0, 20);
    out.set(id, {...recipe, id, params, exits, parent: recipe.id, change});
  }
  for (const {key, type, min, max} of model.params) {
    const value = base[key];
    if (type === 'bool') {
      const params = {...base, [key]: value ? 0 : 1};
      if (!model.valid || model.valid(params)) add(params, recipe.exits, 'condition:' + key);
      continue;
    }
    for (const factor of [.8, 1.2, .9, 1.1, .85, 1.15]) {
      const scaled = value * factor;
      const next = type === 'int' ? Math.round(scaled) : Number(scaled.toFixed(6));
      if (next === value || next < min || next > max || Math.abs(next - value) > Math.abs(value) * .200001) continue;
      const params = {...base, [key]: next};
      if (!model.valid || model.valid(params)) add(params, recipe.exits, 'param:' + key);
    }
  }
  for (const key of ['sl', 'tp', 'hold', 'tr']) {
    const value = recipe.exits[key];
    if (!(value > 0)) continue;
    for (const factor of [.8, .9, 1.1, 1.2]) {
      const next = key === 'hold' ? Math.round(value * factor) : Number((value * factor).toFixed(6));
      if (next > 0 && next !== value && Math.abs(next - value) <= value * .200001) {
        add(recipe.params, {...recipe.exits, [key]: next}, 'exit:' + key);
      }
    }
  }
  return [...out.values()];
}

module.exports = {variants};
