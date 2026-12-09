"""Typed access to the services that create_app() keeps on app.state for the application lifetime.

Routes declare what they use, such as `store: StoreDep`, and tests can replace one through dependency_overrides.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from ..agents.dispatch import SerialTaskQueue
from ..config import Settings
from ..config.assets import AssetBuild
from ..store import RunStore
from .errors import diagnostic_headers


async def get_config(request: Request) -> Settings:
    return request.app.state.config


async def get_store(request: Request) -> RunStore:
    return request.app.state.store


async def get_queue(request: Request) -> SerialTaskQueue:
    return request.app.state.queue


async def get_assets(request: Request) -> AssetBuild:
    return request.app.state.assets


ConfigDep = Annotated[Settings, Depends(get_config)]
StoreDep = Annotated[RunStore, Depends(get_store)]
QueueDep = Annotated[SerialTaskQueue, Depends(get_queue)]
AssetsDep = Annotated[AssetBuild, Depends(get_assets)]


def check_build(request: Request) -> None:
    """Reject a submission from a page built from older assets than the running server."""
    client_build = request.headers.get("X-DHub-Asset-Build")
    if client_build and client_build != request.app.state.assets.id:
        raise HTTPException(409, "The page version changed. Refresh the page before submitting.",
                            headers=diagnostic_headers("ASSET_BUILD_MISMATCH", "assets"))
