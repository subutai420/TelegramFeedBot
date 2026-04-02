"""lxml-based Google Shopping feed parser."""

from dataclasses import dataclass, field
from typing import Optional

from lxml import etree
import structlog

log = structlog.get_logger()

G_NS = "http://base.google.com/ns/1.0"
G = f"{{{G_NS}}}"


@dataclass
class Product:
    """Represents a single product from the feed."""

    id: str
    title: str
    description: str
    link: str
    image_link: str
    price: str
    availability: str
    condition: str = ""
    brand: str = ""
    gtin: str = ""
    product_type: str = ""
    google_product_category: str = ""
    extra: dict = field(default_factory=dict)

    # Reference to the lxml Element for in-place modification
    _element: Optional[object] = field(default=None, repr=False, compare=False)


def _get(element: etree._Element, *tags: str) -> str:
    """Try multiple tag names and return first match (handles g: and plain tags)."""
    for tag in tags:
        # Try with g: namespace
        node = element.find(f"{G}{tag}")
        if node is not None and node.text:
            return node.text.strip()
        # Try plain tag
        node = element.find(tag)
        if node is not None and node.text:
            return node.text.strip()
    return ""


def parse_feed(data: bytes) -> tuple[etree._Element, list[Product]]:
    """Parse a Google Shopping RSS feed.

    Args:
        data: Sanitized XML bytes.

    Returns:
        Tuple of (root element, list of Product objects).

    Raises:
        etree.XMLSyntaxError: If the XML is malformed.
    """
    root = etree.fromstring(data)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Feed has no <channel> element.")

    products: list[Product] = []
    for item in channel.findall("item"):
        product_id = _get(item, "id")
        if not product_id:
            log.warning("skipping_item_no_id")
            continue

        product = Product(
            id=product_id,
            title=_get(item, "title"),
            description=_get(item, "description"),
            link=_get(item, "link"),
            image_link=_get(item, "image_link"),
            price=_get(item, "price"),
            availability=_get(item, "availability"),
            condition=_get(item, "condition"),
            brand=_get(item, "brand"),
            gtin=_get(item, "gtin"),
            product_type=_get(item, "product_type"),
            google_product_category=_get(item, "google_product_category"),
            _element=item,
        )
        products.append(product)

    log.info("feed_parsed", product_count=len(products))
    return root, products


def serialize_feed(root: etree._Element) -> bytes:
    """Serialize the feed back to XML bytes.

    Args:
        root: The root lxml element.

    Returns:
        UTF-8 encoded XML bytes.
    """
    return etree.tostring(
        root,
        pretty_print=True,
        xml_declaration=True,
        encoding="UTF-8",
    )
