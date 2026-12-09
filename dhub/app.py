"""DHub web application: builds the services for one server process and mounts the API routers.

Routes live in dhub/api/, one module per feature. Start the server with `uvicorn dhub.app:app`.
"""

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from .agents.dispatch import TASK_ID, SerialTaskQueue
from .api import ROUTERS, chat
from .api.errors import install_error_handlers
from .config import Settings
from .config.assets import AssetBuild
from .store import RunStore

STATIC_DIR = Path(__file__).with_name("static")


def _configure_logging() -> None:
    # uvicorn configures only its own loggers. Show DHub timing and failure logs on the server console.
    logger = logging.getLogger("dhub")
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(dhub_task_id)s]: %(message)s"))

    def add_task_id(record):
        record.dhub_task_id = TASK_ID.get()
        return True

    handler.addFilter(add_task_id)
    logger.addHandler(handler)
    level = os.environ.get("DHUB_LOG_LEVEL", "INFO").strip().upper()
    logger.setLevel(level if level in logging.getLevelNamesMapping() else logging.INFO)
    logger.propagate = False


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. Without settings, read them from the environment at startup and configure console logging."""

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        config = settings
        if config is None:
            config = Settings.from_env()
            _configure_logging()
        store = RunStore(config.db_path)
        store.recover_unfinished()
        queue = SerialTaskQueue(config.queue_max_pending, config.queue_wait_seconds)
        # Routes read these through the typed dependencies in dhub/api/deps.py.
        application.state.config = config
        application.state.store = store
        application.state.queue = queue
        application.state.assets = AssetBuild(STATIC_DIR)
        try:
            yield
        finally:
            await queue.close()
            store.recover_unfinished()

    application = FastAPI(title="DHub Process Impact Analyser", lifespan=lifespan)
    install_error_handlers(application, request_id_paths={route.path for route in chat.router.routes})
    for router in ROUTERS:
        application.include_router(router)
    return application


app = create_app()
