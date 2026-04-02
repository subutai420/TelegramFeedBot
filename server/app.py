"""FastAPI server — serves the output feed and health endpoint."""

import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response, JSONResponse
import structlog

import config

log = structlog.get_logger()

app = FastAPI(title="FeedBot", docs_url=None, redoc_url=None)


@app.get("/feed.xml", response_class=Response)
async def get_feed() -> Response:
    """Serve the current output feed."""
    if not config.OUTPUT_FEED.exists():
        raise HTTPException(status_code=404, detail="Feed not yet generated. Use /refresh.")
    content = config.OUTPUT_FEED.read_bytes()
    return Response(content=content, media_type="application/xml")


@app.get("/health")
async def health() -> JSONResponse:
    """Health check endpoint."""
    feed_exists = config.OUTPUT_FEED.exists()
    feed_size = config.OUTPUT_FEED.stat().st_size if feed_exists else 0
    feed_mtime = int(config.OUTPUT_FEED.stat().st_mtime) if feed_exists else None

    return JSONResponse({
        "status": "ok",
        "feed": {
            "exists": feed_exists,
            "size_bytes": feed_size,
            "last_modified": feed_mtime,
        },
    })
