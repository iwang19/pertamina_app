from fastapi import FastAPI, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from app.config import APP_NAME, BASE_DIR
from app.db.seed import seed_database
from app.routers import alerts, auth, inventory, opname, pages, procurement, reports, scan

app = FastAPI(
    title=f"{APP_NAME} — Sistem Inventaris & Logistik Maritim PTK",
    version="1.0.0",
)


@app.on_event("startup")
def on_startup():
    seed_database(force=False)


app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/manifest.json")
def pwa_manifest():
    return FileResponse(str(BASE_DIR / "static" / "manifest.json"), media_type="application/manifest+json")


@app.get("/sw.js")
def pwa_service_worker():
    return FileResponse(str(BASE_DIR / "static" / "sw.js"), media_type="application/javascript")


# Register API & Page routers
app.include_router(pages.router)
app.include_router(auth.router)
app.include_router(procurement.router)
app.include_router(inventory.router)
app.include_router(opname.router)
app.include_router(scan.router)
app.include_router(alerts.router)
app.include_router(reports.router)
