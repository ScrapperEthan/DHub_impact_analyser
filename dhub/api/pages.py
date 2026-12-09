"""Desktop pages, versioned static assets and the health endpoint the pages read at startup."""

from fastapi import APIRouter, Request, Response

from ..config.chat import CHAT_LIMITS
from .deps import AssetsDep, ConfigDep

router = APIRouter()


@router.get("/", include_in_schema=False)
def index(request: Request, assets: AssetsDep) -> Response:
    return assets.page("index.html", request)


@router.get("/chat", include_in_schema=False)
def chat_page(request: Request, assets: AssetsDep) -> Response:
    return assets.page("chat.html", request)


@router.get("/assets/{build}/{name:path}", include_in_schema=False)
def versioned_asset(build: str, name: str, assets: AssetsDep) -> Response:
    return assets.asset(name, build=build)


@router.get("/static/{name:path}", include_in_schema=False)
def legacy_assets(request: Request, name: str, assets: AssetsDep) -> Response:
    if name in {"index.html", "chat.html"}:
        return assets.page(name, request)
    return assets.asset(name)


@router.get("/api/health")
def health(response: Response, config: ConfigDep, assets: AssetsDep) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {
        "status": "ok", "data_mode": config.data_mode,
        "chat_mode": "offline" if config.llm.provider == "offline" else "online",
        "asset_build": assets.id, "chat_limits": CHAT_LIMITS,
    }
