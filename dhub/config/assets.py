"""Serve one immutable desktop asset snapshot for the life of the process."""

from hashlib import sha256
from pathlib import Path

from fastapi import Request, Response

from .chat import CHAT_LIMITS


MEDIA_TYPES = {
    ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".txt": "text/plain",
}
CHAT_LIMIT_FIELDS = ("user_chars", "assistant_chars", "history_turns", "context_chars")


class AssetBuild:
    def __init__(self, root: Path):
        digest = sha256()
        self.chat_limits = ",".join(str(CHAT_LIMITS[key]) for key in CHAT_LIMIT_FIELDS)
        digest.update(self.chat_limits.encode() + b"\0")
        self.files = {}
        for file in sorted(root.rglob("*")):
            if file.suffix in MEDIA_TYPES and file.is_file():
                name = file.relative_to(root).as_posix()
                content = file.read_bytes()
                digest.update(name.encode() + b"\0" + sha256(content).digest())
                self.files[name] = (content, MEDIA_TYPES[file.suffix])
        self.id = digest.hexdigest()[:24]

    def page(self, name: str, request: Request) -> Response:
        etag = f'"{self.id}-{name}"'
        headers = {"Cache-Control": "no-cache", "ETag": etag}
        candidates = request.headers.get("if-none-match", "").split(",")
        if any(value.strip().removeprefix("W/") in {etag, "*"} for value in candidates):
            return Response(status_code=304, headers=headers)
        content = self.files[name][0].decode("utf-8")
        content = content.replace('/static/', f'/assets/{self.id}/').replace('__DHUB_BUILD__', self.id)
        return Response(content.replace('__DHUB_CHAT_LIMITS__', self.chat_limits), media_type="text/html", headers=headers)

    def asset(self, name: str, *, build: str | None = None) -> Response:
        if build is not None and build != self.id:
            return Response(status_code=410, headers={"Cache-Control": "no-store"})
        item = self.files.get(name)
        if item is None:
            return Response(status_code=404, headers={"Cache-Control": "no-store"})
        content, media_type = item
        return Response(content, media_type=media_type, headers={
            "Cache-Control": "public, max-age=31536000, immutable" if build else "no-cache",
            "X-Content-Type-Options": "nosniff",
        })
