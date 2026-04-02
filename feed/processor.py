"""Feed processing pipeline: download → sanitize → parse → rules → serialize → save."""

import shutil
import time
from pathlib import Path

import structlog

import config
from db.models import add_feed_log, get_rules
from feed.downloader import download_feed
from feed.parser import parse_feed, serialize_feed, Product
from feed.sanitizer import sanitize_xml_bytes
from rules.engine import apply_rules

log = structlog.get_logger()


def _write_output(data: bytes) -> None:
    """Write feed data to the output file atomically."""
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.OUTPUT_FEED.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(config.OUTPUT_FEED)


def _create_backup() -> None:
    """Copy current output feed to backups directory."""
    if not config.OUTPUT_FEED.exists():
        return
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    # Timestamp-based backup name
    ts = time.strftime("%Y%m%d_%H%M%S")
    dest = config.BACKUP_DIR / f"feed_{ts}.xml"
    shutil.copy2(config.OUTPUT_FEED, dest)

    # Keep only last N backups
    backups = sorted(config.BACKUP_DIR.glob("feed_*.xml"))
    for old in backups[: -config.MAX_BACKUPS]:
        old.unlink()
        log.info("backup_deleted", path=str(old))

    log.info("backup_created", path=str(dest))


def get_backups() -> list[Path]:
    """Return list of backup files sorted newest first."""
    if not config.BACKUP_DIR.exists():
        return []
    return sorted(config.BACKUP_DIR.glob("feed_*.xml"), reverse=True)


async def process_feed(dry_run: bool = False) -> dict:
    """Run the full feed processing pipeline.

    Args:
        dry_run: If True, do not write output or create backup.

    Returns:
        Dict with stats: product_count_in, product_count_out, rules_applied,
        errors, duration_ms.
    """
    start = time.monotonic()
    errors: list[str] = []

    # 1. Get source URL
    source_url = config.SOURCE_FEED_URL
    if not source_url:
        from db.models import get_config
        source_url = await get_config("source_feed_url")

    # 2. Download
    raw = await download_feed(source_url)

    # 3. Sanitize
    clean = sanitize_xml_bytes(raw)

    # 4. Parse
    root, products = parse_feed(clean)
    count_in = len(products)

    # 5. Apply rules
    rules = await get_rules(enabled_only=True)
    products, rules_applied = apply_rules(products, rules)
    count_out = len(products)

    # 6. Sync changes back to XML elements
    _sync_products_to_xml(products)

    # 7. Serialize
    output = serialize_feed(root)

    # 8. Write output (skip on dry run)
    if not dry_run:
        _create_backup()
        _write_output(output)

    duration_ms = int((time.monotonic() - start) * 1000)

    # 9. Log to DB (skip on dry run)
    if not dry_run:
        await add_feed_log(count_in, count_out, rules_applied, errors, duration_ms)

    log.info(
        "feed_processed",
        count_in=count_in,
        count_out=count_out,
        rules_applied=rules_applied,
        duration_ms=duration_ms,
        dry_run=dry_run,
    )

    return {
        "product_count_in": count_in,
        "product_count_out": count_out,
        "rules_applied": rules_applied,
        "errors": errors,
        "duration_ms": duration_ms,
        "dry_run": dry_run,
        "output": output if dry_run else None,
    }


def _sync_products_to_xml(products: list[Product]) -> None:
    """Write modified product fields back to their lxml elements."""
    from lxml import etree

    G_NS = "http://base.google.com/ns/1.0"
    G = f"{{{G_NS}}}"

    field_map = {
        "title": ["title", f"{G}title"],
        "description": ["description", f"{G}description"],
    }

    for product in products:
        el = product._element
        if el is None:
            continue
        for attr, tags in field_map.items():
            value = getattr(product, attr, "")
            for tag in tags:
                node = el.find(tag)
                if node is not None:
                    node.text = value
                    break
