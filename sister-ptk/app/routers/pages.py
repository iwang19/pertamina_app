import inspect
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from app.config import APP_NAME, APP_SUBTITLE, BASE_DIR, PILOT_AREA
from app.core.security import get_optional_user

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
router = APIRouter(tags=["Halaman Web"])

# Deteksi signature TemplateResponse agar kompatibel dengan Starlette 0.26 maupun 0.36+ / 1.0+
_TR_FIRST_PARAM = list(inspect.signature(templates.TemplateResponse).parameters.keys())[0]


def _template_response(request: Request, template_name: str, context: dict):
    if _TR_FIRST_PARAM == "request":
        return templates.TemplateResponse(request=request, name=template_name, context=context)
    return templates.TemplateResponse(template_name, {"request": request, **context})


def _render(request: Request, template_name: str, active_nav: str, page_title: str):
    user = get_optional_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    return _template_response(
        request,
        template_name,
        {
            "user": user,
            "active_nav": active_nav,
            "page_title": page_title,
            "app_name": APP_NAME,
            "app_subtitle": APP_SUBTITLE,
            "pilot_area": PILOT_AREA,
        },
    )


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    user = get_optional_user(request)
    if user:
        return RedirectResponse(url="/", status_code=302)
    return _template_response(
        request,
        "login.html",
        {
            "app_name": APP_NAME,
            "app_subtitle": APP_SUBTITLE,
            "pilot_area": PILOT_AREA,
        },
    )


@router.get("/", response_class=HTMLResponse)
def dashboard_page(request: Request):
    return _render(request, "dashboard.html", "dashboard", "Dasbor Eksekutif & Ringkasan Operasional")


@router.get("/users", response_class=HTMLResponse)
def users_page(request: Request):
    return _render(request, "users.html", "users", "Pengguna, Matriks RBAC & Audit Trail")


@router.get("/procurement", response_class=HTMLResponse)
def procurement_page(request: Request):
    return _render(request, "procurement.html", "procurement", "Pengadaan Digital, Vendor & PO")


@router.get("/inventory", response_class=HTMLResponse)
def inventory_page(request: Request):
    return _render(request, "inventory.html", "inventory", "Stok Gudang, Inbound, Outbound & Mutasi")


@router.get("/opname", response_class=HTMLResponse)
def opname_page(request: Request):
    return _render(request, "opname.html", "opname", "Stock Opname & Hitung Buta")


@router.get("/scanner", response_class=HTMLResponse)
def scanner_page(request: Request):
    return _render(request, "scanner.html", "scanner", "Pemindaian QR (PWA) & Cetak Label")


@router.get("/alerts", response_class=HTMLResponse)
def alerts_page(request: Request):
    return _render(request, "alerts.html", "alerts", "Peringatan ROP & Prediksi Docking")


@router.get("/reports", response_class=HTMLResponse)
def reports_page(request: Request):
    return _render(request, "reports.html", "reports", "Pusat Laporan & Valuasi Persediaan")
