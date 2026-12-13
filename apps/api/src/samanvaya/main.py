"""Single-origin product API, live conversation and built React application."""
import os
import logging
from uuid import uuid4
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as WebError
from .product import access, inventory_mcp, supplier, sourcing
from .intelligence import live
from fastapi.staticfiles import StaticFiles


def create_app(web_dist: Path | None = None) -> FastAPI:
    application = FastAPI(title="Samanvaya", version="0.1.0", docs_url=None, redoc_url=None)
    dist = web_dist or Path(os.environ.get("WEB_DIST_DIR", Path(__file__).resolve().parents[3] / "web" / "dist"))

    # Cloud Run reserves some paths ending in "z"; use a public-safe probe path.
    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/api/v1/ping")
    def ping() -> dict[str, str]:
        return {"status": "ok", "service": "samanvaya", "contract_version": "1"}

    def error(status, message):
        return JSONResponse({"error":{"code":f"http_{status}","message":message,
                                      "request_id":uuid4().hex}},status_code=status)

    @application.exception_handler(WebError)
    async def http_error(request, exc):
        return error(exc.status_code, exc.detail if isinstance(exc.detail,str) else "Request failed.")

    @application.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        issue = exc.errors()[0]
        return error(422, f"{issue['loc'][-1]} — {issue['msg']}")

    @application.middleware("http")
    async def headers(request, call_next):
        size = request.headers.get("content-length","0")
        if not size.isdecimal() or len(size)>10 or int(size)>6_000_000:
            return error(413, "Upload a file under 5 MB.")
        try:
            response = await call_next(request)
        except Exception as exc:
            logging.error("Operation failed (%s)",type(exc).__name__)
            response = error(503,"This operation is temporarily unavailable. Please retry.")
        response.headers.update({
            "X-Content-Type-Options":"nosniff", "Referrer-Policy":"no-referrer",
            "X-Frame-Options":"DENY", "Permissions-Policy":"microphone=(self), camera=()",
            "Content-Security-Policy":"default-src 'self'; connect-src 'self' wss: https://*.googleapis.com; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'self'",
            "Cache-Control":"private, no-store" if request.url.path.startswith("/api/") else "no-cache",
        })
        return response

    for module in (access, supplier, inventory_mcp, sourcing, live):
        application.include_router(module.router)

    if (dist / "assets").is_dir():
        application.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    if (dist / "bots").is_dir():
        application.mount("/bots", StaticFiles(directory=dist / "bots"), name="bots")

    @application.get("/{route:path}", include_in_schema=False)
    def web(route: str) -> FileResponse:
        if route not in {"", "buyer", "supplier", "admin", "account"}:
            raise HTTPException(404, "Not found")
        if not (dist / "index.html").is_file():
            raise HTTPException(503, "Web build missing. Run npm run build in apps/web or use Vite on port 5173.")
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return application


app = create_app()
