"""Thin composition root, owned by Developer A. Product routes are not implemented yet."""
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


def create_app(web_dist: Path | None = None) -> FastAPI:
    application = FastAPI(title="Samanvaya", version="0.1.0", docs_url=None, redoc_url=None)
    dist = web_dist or Path(os.environ.get("WEB_DIST_DIR", Path(__file__).resolve().parents[3] / "web" / "dist"))

    @application.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/api/v1/ping")
    def ping() -> dict[str, str]:
        return {"status": "ok", "service": "samanvaya", "contract_version": "1"}

    @application.get("/api/v1/me")
    def current_user() -> None:
        raise HTTPException(501, "Authentication is not implemented in the deployment starter.")

    if (dist / "assets").is_dir():
        application.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @application.get("/{route:path}", include_in_schema=False)
    def web(route: str) -> FileResponse:
        if route not in {"", "buyer", "supplier", "admin"}:
            raise HTTPException(404, "Not found")
        if not (dist / "index.html").is_file():
            raise HTTPException(503, "Web build missing. Run npm run build in apps/web or use Vite on port 5173.")
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return application


app = create_app()
