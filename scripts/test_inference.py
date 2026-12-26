"""Smoke-test real inference using two harmless fixtures. No database submissions."""
import argparse
from time import perf_counter
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import statistics
import json


def run(port):
    base = f"http://127.0.0.1:{port}/api/ai/"
    with urlopen(base+"status",timeout=60) as res:
        active = json.load(res)["social"]
    def predict(text,profile="social",language="en"):
        payload = json.dumps(dict(text=text,profile=profile,language=language)).encode()
        request = Request(base+"classify",data=payload,headers={"Content-Type":"application/json"})
        start = perf_counter()
        try:
            with urlopen(request,timeout=60) as res:
                data = json.load(res)
                return {k:data.get(k) for k in ("model","label","threshold","margin")},round((perf_counter()-start)*1000,1)
        except HTTPError as exc:
            return exc.code,None
    sample = "Security researchers reported a ransomware campaign targeting corporate file servers."
    results = [predict(sample) for _ in range(11)]
    assert all(r[0]["model"] == active["model"] and r[0]["margin"] is not None for r in results)
    out = dict(positive=results[0],negative=predict("We had pancakes and tea for breakfast on a sunny morning."),
               short=predict("OK"),unsupported=predict(sample,language="ru"),report=predict(sample,"report"),
               invalid=predict(sample,"bad"),oversize=predict("x"*20001),warm_http_ms=[x[1] for x in results[1:]])
    assert out["positive"][0]["label"] == "relevant" and out["negative"][0]["label"] == "low_relevance"
    assert out["negative"][0]["model"] == active["model"] and active["available"]
    assert out["short"][0]["label"]==out["unsupported"][0]["label"]=="not_evaluated"
    assert out["invalid"][0]==422 and out["oversize"][0]==413 and out["report"][0]["margin"] is not None
    out["median_ms"] = statistics.median(out["warm_http_ms"])
    return out


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,choices=[8200,8201],default=8200)
    print(json.dumps(run(parser.parse_args().port),indent=2))
