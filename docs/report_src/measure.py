"""Run from anywhere with the project dependencies. Uses a fresh local EVM only.
The archived measurements are never overwritten unless an explicit path is given.
"""
import hashlib
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter_ns
import sys
import platform
from importlib import metadata

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
os.environ["CHAIN_MODE"] = "demo"
sys.path.insert(0, str(BASE))
from app import app

client = app.test_client()
ledger = app.extensions["ledger"]
assert ledger.mode == "demo"
eth = ledger.w3.eth
head = eth.block_number
config = client.get("/api/config").get_json()
seed = client.get("/api/foods").get_json()["items"]
assert [(x["id"],x["approved"]) for x in seed] == [(4,False),(3,False),(2,False),(1,True)]
assert sum(len(f["history"]) for f in seed) == 12
assert [x["amountCents"] for x in seed] == [0,76500,32000,50000]
assert all(x["approved"] == (x["status"] == "Received") for x in seed)
def flask_read(i):
    return client.get(f"/api/foods/{i}").get_json()

def chain_read(i):
    return ledger.snapshot(i, head)

def match(i, a, b):
    assert a["id"] == i == b["id"]
    assert all(a[k] == v for k,v in b.items()), (a,b)
    assert len(b) > 10 and "history" in a

for i in range(1,5):
    match(i, flask_read(i), chain_read(i))

pairs=[]
for r in range(25):
    for offset in range(4):
        i=1+((r+offset)%4)
        samples={}
        times={"round":r+1,"batch":i}
        methods=[("api",flask_read),("direct",chain_read)]
        if (r+i)%2: methods.reverse()
        for mode, fn in methods:
            t0=perf_counter_ns()
            samples[mode]=fn(i)
            times[mode]=(perf_counter_ns()-t0)/1e6
        match(i,samples["api"],samples["direct"])
        pairs.append(times)
assert head==eth.block_number
summary={k:{"median_ms":median(t[k] for t in pairs), "p95_ms":sorted(t[k] for t in pairs)[94]} for k in ("api","direct")}
failed=[]
for label, role, method, args in [
    ("Wrong role","producer","createOrder",[4,300]),
    ("Inspection before order","inspector","inspectFood",[4,True,"No order yet"]),
    ("Receipt after failure","buyer","confirmReceipt",[2]),
    ("Approval after failure","buyer","approvePayable",[2]),
    ("Approval before receipt","buyer","approvePayable",[3]),
    ("Duplicate approval","buyer","approvePayable",[1]),
]:
    before = eth.block_number
    res=client.post("/api/demo/tx",json={"role":role,"method":method,"args":args})
    assert res.status_code == 400, res.get_json()
    assert eth.block_number==before+1
    tx=eth.get_block("latest").transactions[0]
    receipt=eth.get_transaction_receipt(tx)
    assert receipt.status==0 and len(receipt.logs)==0
    assert client.get("/api/foods").get_json()["items"]==seed
    failed.append({"label":label,"role":role,"method":method,"args":args,"status":receipt.status,"txHash":ledger.w3.to_hex(tx),"gas":receipt.gasUsed,"logs":len(receipt.logs)})

gas={e["event"]:e["gasUsed"] for e in seed[-1]["history"]}
summary.update({"reverted":len(failed),"seed_1_gas":gas,"seed_1_total_gas":sum(gas.values()),"seed_2_total_gas":sum(e["gasUsed"] for e in seed[-2]["history"]),"seed_approved_cents":sum(x["amountCents"] for x in seed if x["approved"])})
out={"summary":summary, "python":platform.python_version(), "os":platform.system(), "dependencies":{k:metadata.version(k) for k in ["Flask","SQLAlchemy","web3","eth-tester","py-evm"]},
     "sha256_lf_normalised":{f:hashlib.sha256((BASE/f).read_bytes().replace(b"\r\n",b"\n")).hexdigest() for f in ["contracts/FoodTrace.sol","contracts/Settlement.sol","static/abi/FoodTrace.json","static/abi/Settlement.json","app.py","ledger.py","projection.py"]},
     "head":head,"deployment":config,"seed":seed,"rejections":failed,"paired_reads_ms":pairs}
target=Path(sys.argv[1]) if len(sys.argv)>1 else HERE/"replay.json"
target.write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8")
print(json.dumps(summary,indent=2))
