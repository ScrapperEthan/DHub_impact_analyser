"""HTTP API: one router per feature plus shared dependencies, diagnostic errors and NDJSON streams.

dhub/app.py builds the application and includes the routers in ROUTERS order.
"""

from . import chat, pages, runs

ROUTERS = (pages.router, chat.router, runs.router)
