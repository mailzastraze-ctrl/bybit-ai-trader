"""Run two warm, alternating passes per revision on one CPU per laboratory."""
import argparse
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fixtures import make

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def run_lab(name, baseline, current, work, fixtures, cpus):
    env = dict(os.environ, NUMBA_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               GOMAXPROCS="1", BPE_DATA_DIR=str(work), NUMBA_CACHE_DIR=str(work / "numba"))
    roots = {"old": baseline, "new": current}
    if name == "atlas":
        for version, root in roots.items():
            copy = work / f"atlas-{version}"
            shutil.copytree(root / "atlas", copy, dirs_exist_ok=True)
            shutil.copyfile(HERE / "atlas_test.go", copy / "stage2_bench_test.go")
        env["STAGE2_FIXTURES"] = str(fixtures)

    def invoke(command, **extra):
        prefix = ["taskset", "-c", str(cpus[name])] if name in cpus else []
        subprocess.run(prefix + list(map(str, command)), env=env | extra, check=True)

    for arm in ("old1", "new1", "new2", "old2"):
        version = arm[:3]
        root = roots[version]
        output = work / f"{name}-{arm}.json"
        if name == "atlas":
            invoke(["go", "-C", work / f"atlas-{version}", "test", "-buildvcs=false",
                    "-count=1", "-run", "^TestStage2SyntheticDiscovery$"],
                   STAGE2_OUTPUT=str(output))
        elif name == "auto":
            invoke(["node", HERE / "autolab.cjs", root, fixtures, output])
        else:
            invoke([sys.executable, HERE / "patternlab_bench.py", root, fixtures, output])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="Checkout of the reference revision")
    parser.add_argument("output", type=Path, help="New scratch directory for fixtures and measurements")
    parser.add_argument("--cpus", type=int, nargs=3, metavar=("AUTO", "PATTERN", "ATLAS"))
    args = parser.parse_args()
    work = args.output.resolve()
    work.mkdir(parents=True)
    fixtures = work / "fixtures"
    make(fixtures, "dense")
    shutil.copyfile(fixtures / "cases.json", work / "cases.json")
    names = ("auto", "pattern", "atlas")
    cpus = dict(zip(names, args.cpus or ()))
    with ThreadPoolExecutor(max_workers=3 if cpus else 1) as executor:
        jobs = [executor.submit(run_lab, name, args.baseline.resolve(), ROOT, work, fixtures, cpus)
                for name in names]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()
