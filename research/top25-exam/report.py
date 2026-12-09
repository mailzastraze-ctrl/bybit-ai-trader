"""SPA, scoring and final one-asset-one-row historical report; fail closed."""
import json,sys,math,pathlib
import numpy as np
from arch.bootstrap import SPA,StepM
P=pathlib.Path
g=json.loads(P("research/top25-exam/protocol.json").read_text())["gates"]
def clamp(x):return min(1,max(0,x))
def score(a):
    if not a.get("selected"):return a
    s=a.pop("spaInput",None)
    a["spa"]={"p":None,"superior":False}
    if s and s["series"]:
        try:
            rows=s["series"]; idx=next(i for i,x in enumerate(rows) if x["key"]==s["selected"])
            mat=-np.asarray([x["r"] for x in rows],float).T
            if mat.shape[0]<100 or mat.shape[1]<10 or not np.isfinite(mat).all():raise ValueError("insufficient SPA matrix")
            # 0 = cash benchmark. Higher loss differential is superior.
            reps=max(2000,math.ceil(2/a["alpha"]))
            pvals=[];sup=[]
            for block in (7,30):
                spa=SPA(np.zeros(mat.shape[0]),mat,block_size=block,reps=reps,seed=20261209)
                spa.compute()
                pvals.append(float(spa.pvalues["consistent"]))
                step=StepM(np.zeros(mat.shape[0]),mat,size=a["alpha"],block_size=block,reps=reps,seed=20261209)
                step.compute()
                sup.append(idx in step.superior_models)
            a["spa"]={"p":max(pvals),"pvals":pvals,"superior":all(sup),"models":mat.shape[1],"reps":reps}
        except Exception as e:a["spa"]["error"]=str(e)
    spa=a["spa"];a["gates"]["spa"]=spa["p"] is not None and spa["p"]<=a["alpha"] and spa["superior"]
    h=a["holdout"];f=a["full"];p=lambda v:clamp(1-v/.05)
    required=[a["dsr"],a["psr"],a["pbo"],spa["p"],a["wf"],a["cpcv"],a["oosP"]]+[n["p"] for n in a["nulls"]]
    if all(v is not None and math.isfinite(v) for v in required):
        reliability=8*a["dsr"]+5*a["psr"]+8*(1-a["pbo"])+7*p(spa["p"])*spa["superior"]+6*p(max(n["p"] for n in a["nulls"]))+6*p(a["oosP"])
        stability=6*a["wf"]+6*a["cpcv"]+5*min(.5*(1-x["pLoss"])+.5*clamp(1-x["dd95"]/50) for x in a["mc"])+5*sum(clamp((x["pf"]-1)/.5) for x in a["stress"])/2+5*a["neighborShare"]+3*a["regimeShare"]
        returns=6*clamp(h["pf"]-1)+5*clamp(h["calmar"]/3)+4*clamp(h["sortino"]/3)+5*clamp(1-h["dd"]/35)
        frequency=5*clamp(f["tpm"]/30)+5*clamp(f["n"]/300)
        a["scoreParts"]=[reliability,stability,returns,frequency]
        a["score"]=round(sum(a["scoreParts"]),3)
    else:a["score"]=None
    a["historicalSurvivor"]=all(a["gates"].values()) and a["score"] is not None
    a["qualified"]=False # historical reused, independent forward / actual historical spread and exact parity not certified
    a["missingFinalGates"]=["independent project-wide forward","all applicable prior gates and cross-exchange validation","historical execution friction and exact parity"]
    return a
def shard(folder):
    for file in P(folder).glob("*.json"):
        a=json.loads(file.read_text())
        try:
            a=score(a); file.write_text(json.dumps(a,allow_nan=False))
            if a.get("selected"):print("SCORE",a["pair"],a.get("score"),"failed",[k for k,v in a["gates"].items() if not v],flush=True)
        except Exception as e:
            print("SCORE ERROR",file.name,str(e),flush=True)
            a.pop("spaInput",None);a.update(score=None,qualified=False,scoreError=str(e));file.write_text(json.dumps(a))
def merge(folder):
    inv=json.loads(P("work/inventory.json").read_text());results={}
    for file in P(folder).rglob("*.json"):
        try:a=json.loads(file.read_text())
        except Exception:continue
        if "pair" in a:results[a["pair"]]=a
    for p in inv["pairs"]:
        if p not in results:results[p]={"pair":p,"error":"no completed result","qualified":False}
    rows=list(results.values())
    rank=sorted((a for a in rows if a.get("historicalSurvivor")),key=lambda a:-a["score"])
    qualified=[a for a in rank if a.get("qualified")]
    output={"inventory":{k:v for k,v in inv.items() if k!="pairs"},"assetCount":len(inv["pairs"]),"completed":sum(bool(x.get("full")) for x in rows),"historicalSurvivors":len(rank),"qualified":len(qualified),"top25":qualified[:25],"historicalOnly":rank,"all":rows}
    P("work/final").mkdir(parents=True,exist_ok=True)
    P("work/final/results.json").write_text(json.dumps(output))
    lines=["|Coin|Strategy|TF|PF holdout|DD holdout %|Trades/month full|DSR|PSR|PBO|SPA p|Score|Status|","|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for a in rank[:25]:
        c=a["selected"]["c"];h=a["holdout"];f=a["full"]
        lines.append("|"+"|".join(map(str,[a["pair"],c["id"],c["timeframe"],round(h["pf"],3),round(h["dd"],2),round(f["tpm"],2),round(a["dsr"],4),round(a["psr"],4),round(a["pbo"],3),a["spa"]["p"],a["score"],"historical only"]))+"|")
    header=f"Inventory: {output['assetCount']} assets / {inv['configs']} configs. Completed full exams: {output['completed']}. Historical survivors: {len(rank)}. Qualified: {len(qualified)}.\\nHistorical only, no automatic admission; missing never passes.\\n"
    print(header+"\\n"+"\\n".join(lines))
    P("work/final/REPORT.md").write_text(header.replace("\\n","\n")+"\n"+"\n".join(lines)+"\n")
if __name__=="__main__":
    (shard if sys.argv[1]=="shard" else merge)(sys.argv[2])
