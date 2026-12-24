"""Demo ↔ shadow pairing per strategy (control-room table)."""
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "src/aitrader/web/static/demoshadow.js"


@pytest.mark.skipif(not shutil.which("node"), reason="node unavailable")
def test_demo_and_shadow_trades_are_paired_once_within_one_candle():
    code = r"""
const vm = require("node:vm"), fs = require("node:fs"), assert = require("node:assert/strict");
const ctx = {window:{}};
vm.runInNewContext(fs.readFileSync(process.argv[1],"utf8"),ctx);
const H=3600e3, t0=Date.parse("2026-12-14T00:00:00Z"), iso=(t)=>new Date(t).toISOString().replace("T"," ").replace(".000Z","+00:00");
const st={end:"2026-12-24T00:00:00Z",strategies:[{group:"A",id:"x",pair:"X",trades:[]},
 {group:"C",id:"x",pair:"X",coin:"X",timeframe:"2h",frozen:"2026-12-13T00:00:00Z",
  trades:[[t0,t0+H,-1,3,"tp"],[t0+48*H,t0+50*H,1,-1,"stop"],[t0+96*H,t0+97*H,1,0,"end"]]}]};
const d=(t,short,close)=>({sleeve_id:"x",pair:"X",open_date:iso(t),is_short:short,open_rate:100,close_rate:close});
const tr={system_since:"2026-12-06T00:00:00Z",closed:[d(t0+H,1,98),d(t0+H,1,98),d(t0+48*H,1,99),d(t0-100*H,0,101)],
 open:[{enter_tag:"x",pair:"X",open_date:iso(t0+96*H),is_short:false}]};
const [r,...rest]=ctx.window.DemoShadow.compare(st,tr);
assert.equal(rest.length,0);
assert.deepEqual([r.demoN,r.shadowN,r.matched,r.onlyDemo,r.onlyShadow,r.closed],[4,3,2,2,1,1]);
assert.ok(Math.abs(r.demoRet-2)<1e-9);assert.equal(r.shadowRet,3);
"""
    subprocess.run(["node", "-e", code, str(SCRIPT)], check=True, capture_output=True, text=True)
