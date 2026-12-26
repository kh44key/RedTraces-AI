"""Optional loopback-only classifier for offline evaluation when the main stack is unavailable.

No collectors, response functions, sessions, private feed routes or database connections.
Run with python -m api.local_inference from redtraces-core in the pinned CPU environment.
"""
import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

if __name__ == "__main__":
    os.environ.setdefault("CTI_SOCIAL_DIRECTORY", str(Path(__file__).resolve().parents[2]/"outputs/social-v2/runtime"))
    os.environ["HF_HUB_OFFLINE"] = "1"

from api.relevance import router
from common.relevance_ai import social_status, model_status


def create_app():
    app = FastAPI(title="RedTraces offline inference", docs_url=None, redoc_url=None, openapi_url=None)
    origins = ["http://localhost:5175", "http://127.0.0.1:5175"]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost","127.0.0.1"])
    app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=["GET","POST"],
                       allow_headers=["Content-Type"])

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if request.headers.get("origin") not in [None,*origins]:
            return JSONResponse({"detail":"Local dashboard only"},403)
        if request.method == "POST":
            length = request.headers.get("content-length","")
            if not length.isdecimal() or len(length)>6 or int(length)>260000:
                return JSONResponse({"detail":"Invalid request length"},413)
        return await call_next(request)

    app.include_router(router)
    return app


if __name__ == "__main__":
    if not model_status()["available"] or not social_status()["available"]:
        raise RuntimeError("Trusted local models are unavailable")
    uvicorn.run(create_app(), host="127.0.0.1",port=8201,access_log=False)
