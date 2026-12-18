"""Regression for whole-pool ordering before rendering the first page."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "src/aitrader/web/static/shadowbook.js"

@pytest.mark.skipif(not shutil.which("node") or not SCRIPT.exists(), reason="node or browser script unavailable")
def test_shadow_sort_is_global_numeric_and_deterministic():
    code = r"""
const vm = require("node:vm"), fs = require("node:fs"), assert = require("node:assert/strict");
const ctx = {window:{}, setInterval:()=>{}, localStorage:{getItem:()=>null}};
vm.runInNewContext(fs.readFileSync(process.argv[1],"utf8"),ctx);
const sort = ctx.window.ShadowBook.sortRows;
const rows=Array.from({length:3693},(_,i)=>({id:"r"+i,pair:"X",rank:i,group:"D",coin:"X",fwd:{ret:3693-i,n:1,open:0,pf:null}}));
rows[3692].fwd={ret:-10,n:7,open:0,pf:2};
rows[2000].fwd={ret:-2,n:3,open:1,pf:1};
rows[1000].fwd={ret:-1,n:3,open:0,pf:0};
const page=sort(rows,{col:6,dir:-1}).slice(0,100);
assert.equal(page[0].id,"r3692");assert.equal(page[1].id,"r2000");assert.equal(page[2].id,"r1000");
assert.equal(rows[0].id,"r0");assert.equal(sort(rows,{col:7,dir:1})[0].fwd.pf,0);
assert.equal(sort(rows,{col:7,dir:-1})[0].fwd.pf,2);
assert.equal(sort(rows,{col:7,dir:-1}).at(-1).fwd.pf,null);
assert.equal(sort(rows,{col:5,dir:-1})[0].id,"r0");
"""
    subprocess.run(["node", "-e", code, str(SCRIPT)], check=True, capture_output=True, text=True)
