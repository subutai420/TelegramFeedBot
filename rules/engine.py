"""Rule execution engine — applies rules in order to a product list."""

import structlog

from db.models import Rule
from feed.parser import Product
from rules.types import get_rule_func

log = structlog.get_logger()


def apply_rules(products: list[Product], rules: list[Rule]) -> tuple[list[Product], int]:
    """Apply all enabled rules in order.

    Args:
        products: Input product list.
        rules: Rules to apply (already filtered to enabled only, sorted by position).

    Returns:
        Tuple of (transformed product list, number of rules applied).
    """
    applied = 0
    for rule in rules:
        func = get_rule_func(rule.type)
        if func is None:
            log.warning("unknown_rule_type", rule_id=rule.id, rule_type=rule.type)
            continue

        count_before = len(products)
        products = func(products, rule.params)
        count_after = len(products)

        log.info(
            "rule_applied",
            rule_id=rule.id,
            rule_type=rule.type,
            products_before=count_before,
            products_after=count_after,
        )
        applied += 1

    return products, applied
