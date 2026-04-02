"""Google Shopping feed validator."""

from dataclasses import dataclass

from feed.parser import Product

REQUIRED_FIELDS = ["id", "title", "description", "link", "image_link", "price", "availability"]


@dataclass
class ValidationResult:
    """Result of validating the full feed."""

    total: int
    valid: int
    issues: dict[str, list[str]]  # field -> list of product IDs missing it

    @property
    def invalid(self) -> int:
        return self.total - self.valid

    def summary(self) -> str:
        """Human-readable summary for Telegram."""
        lines = [
            f"*Validace feedu*",
            f"Celkem produktů: {self.total}",
            f"✅ Validních: {self.valid}",
            f"❌ S problémy: {self.invalid}",
        ]
        if self.issues:
            lines.append("\n*Chybějící povinná pole:*")
            for field, ids in self.issues.items():
                preview = ", ".join(ids[:5])
                more = f" (+{len(ids) - 5} dalších)" if len(ids) > 5 else ""
                lines.append(f"• `{field}`: {len(ids)} produktů — {preview}{more}")
        return "\n".join(lines)


def validate_feed(products: list[Product]) -> ValidationResult:
    """Validate all products against required Google Shopping fields.

    Args:
        products: List of parsed products.

    Returns:
        ValidationResult with counts and issue details.
    """
    issues: dict[str, list[str]] = {f: [] for f in REQUIRED_FIELDS}

    for product in products:
        for field in REQUIRED_FIELDS:
            value = getattr(product, field, "")
            if not value:
                issues[field].append(product.id)

    # Remove fields with no issues
    issues = {k: v for k, v in issues.items() if v}

    invalid_ids = set()
    for ids in issues.values():
        invalid_ids.update(ids)

    return ValidationResult(
        total=len(products),
        valid=len(products) - len(invalid_ids),
        issues=issues,
    )


def get_missing_field(products: list[Product], field_name: str) -> list[str]:
    """Return IDs of products missing a specific field.

    Args:
        products: List of parsed products.
        field_name: Field to check.

    Returns:
        List of product IDs with missing field.
    """
    if field_name not in REQUIRED_FIELDS:
        return []
    return [p.id for p in products if not getattr(p, field_name, "")]
