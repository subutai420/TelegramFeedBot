"""Rule type definitions and registry."""

from typing import Callable

from feed.parser import Product
from feed.sanitizer import sanitize_text

# Signature: (products, params) -> filtered products list
RuleFunc = Callable[[list[Product], dict], list[Product]]

_REGISTRY: dict[str, RuleFunc] = {}


def register(name: str) -> Callable:
    """Decorator to register a rule function."""
    def decorator(func: RuleFunc) -> RuleFunc:
        _REGISTRY[name] = func
        return func
    return decorator


def get_rule_func(rule_type: str) -> RuleFunc | None:
    """Return the function for a rule type, or None if unknown."""
    return _REGISTRY.get(rule_type)


# ---------------------------------------------------------------------------
# Title rules
# ---------------------------------------------------------------------------


@register("replace_title")
def rule_replace_title(products: list[Product], params: dict) -> list[Product]:
    """Find & replace in all titles."""
    find = params.get("find", "")
    replace = params.get("replace", "")
    if not find:
        return products
    for p in products:
        p.title = p.title.replace(find, replace)
    return products


@register("set_title")
def rule_set_title(products: list[Product], params: dict) -> list[Product]:
    """Set title for a specific product."""
    product_id = params.get("product_id", "")
    value = params.get("value", "")
    for p in products:
        if p.id == product_id:
            p.title = value
            break
    return products


@register("prepend_title")
def rule_prepend_title(products: list[Product], params: dict) -> list[Product]:
    """Prepend text to all titles."""
    text = params.get("text", "")
    if not text:
        return products
    for p in products:
        p.title = f"{text}{p.title}"
    return products


@register("append_title")
def rule_append_title(products: list[Product], params: dict) -> list[Product]:
    """Append text to all titles."""
    text = params.get("text", "")
    if not text:
        return products
    for p in products:
        p.title = f"{p.title}{text}"
    return products


# ---------------------------------------------------------------------------
# Description rules
# ---------------------------------------------------------------------------


@register("replace_desc")
def rule_replace_desc(products: list[Product], params: dict) -> list[Product]:
    """Find & replace in all descriptions."""
    find = params.get("find", "")
    replace = params.get("replace", "")
    if not find:
        return products
    for p in products:
        p.description = p.description.replace(find, replace)
    return products


@register("set_description")
def rule_set_description(products: list[Product], params: dict) -> list[Product]:
    """Set description for a specific product."""
    product_id = params.get("product_id", "")
    value = params.get("value", "")
    for p in products:
        if p.id == product_id:
            p.description = value
            break
    return products


@register("strip_html_desc")
def rule_strip_html_desc(products: list[Product], params: dict) -> list[Product]:
    """Remove HTML tags from all descriptions."""
    import re
    tag_re = re.compile(r"<[^>]+>")
    for p in products:
        p.description = sanitize_text(tag_re.sub("", p.description))
    return products


# ---------------------------------------------------------------------------
# Exclusion rules
# ---------------------------------------------------------------------------


@register("exclude_id")
def rule_exclude_id(products: list[Product], params: dict) -> list[Product]:
    """Exclude a product by ID."""
    product_id = params.get("product_id", "")
    return [p for p in products if p.id != product_id]


@register("exclude_keyword")
def rule_exclude_keyword(products: list[Product], params: dict) -> list[Product]:
    """Exclude products with a keyword in the title."""
    keyword = params.get("keyword", "").lower()
    if not keyword:
        return products
    return [p for p in products if keyword not in p.title.lower()]


@register("exclude_no_image")
def rule_exclude_no_image(products: list[Product], params: dict) -> list[Product]:
    """Exclude products without an image."""
    return [p for p in products if p.image_link]


@register("exclude_no_price")
def rule_exclude_no_price(products: list[Product], params: dict) -> list[Product]:
    """Exclude products with missing or zero price."""
    def has_price(p: Product) -> bool:
        if not p.price:
            return False
        try:
            amount = float(p.price.split()[0].replace(",", "."))
            return amount > 0
        except (ValueError, IndexError):
            return False
    return [p for p in products if has_price(p)]
