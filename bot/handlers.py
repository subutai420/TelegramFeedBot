"""Telegram command handlers."""

import structlog
from telegram import Update
from telegram.ext import ContextTypes

import config
from bot.auth import authorized_only
from db.database import init_db
from db.models import (
    add_rule,
    delete_rule,
    get_config,
    get_feed_log,
    get_rules,
    reorder_rule,
    set_config,
    set_rule_enabled,
)
from feed.parser import Product
from feed.processor import get_backups, process_feed
from feed.validator import validate_feed, get_missing_field

log = structlog.get_logger()

# In-memory cache of last parsed products (refreshed on each /refresh)
_last_products: list[Product] = []


def _fmt_rule(rule) -> str:
    status = "✅" if rule.enabled else "❌"
    return f"{status} `[{rule.id}]` *{rule.type}* — {rule.description} (pos: {rule.position})"


# ---------------------------------------------------------------------------
# Feed management
# ---------------------------------------------------------------------------


@authorized_only
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    feed_url = config.SOURCE_FEED_URL or await get_config("source_feed_url") or "není nastaven"
    feed_set = "✅ nastaven" if feed_url != "není nastaven" else "❌ není nastaven"
    await update.message.reply_text(
        f"👋 Vítej v FeedBotu!\n\n"
        f"Zdroj feedu: {feed_set}\n\n"
        f"Použij /help pro seznam příkazů."
    )


@authorized_only
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "*Správa feedu*\n"
        "/set\\_feed <url> — nastaví zdrojový feed\n"
        "/refresh — ruční obnova feedu\n"
        "/status — stav feedu\n"
        "/stats — statistiky feedu\n"
        "/validate — validace Google Shopping polí\n\n"
        "*Titulky*\n"
        "/title <id> <text> — nastaví titulek produktu\n"
        "/replace\\_title <hledat> | <náhrada> — hromadná náhrada\n"
        "/prepend\\_title <text> — přidá text na začátek\n"
        "/append\\_title <text> — přidá text na konec\n\n"
        "*Popisy*\n"
        "/description <id> <text> — nastaví popis produktu\n"
        "/replace\\_desc <hledat> | <náhrada> — hromadná náhrada\n"
        "/strip\\_html — odstraní HTML z popisů\n\n"
        "*Filtrování*\n"
        "/exclude <id> — vyloučí produkt\n"
        "/exclude\\_keyword <slovo> — vyloučí dle klíčového slova\n"
        "/exclude\\_no\\_image — vyloučí produkty bez obrázku\n"
        "/exclude\\_no\\_price — vyloučí produkty bez ceny\n"
        "/exclusions — seznam vyloučení\n"
        "/include <rule\\_id> — odstraní vyloučení\n\n"
        "*Diagnostika*\n"
        "/product <id> — náhled produktu\n"
        "/missing <pole> — produkty s chybějícím polem\n"
        "/search <dotaz> — hledání v titulcích\n\n"
        "*Pravidla*\n"
        "/rules — seznam pravidel\n"
        "/disable <id> — deaktivuje pravidlo\n"
        "/enable <id> — aktivuje pravidlo\n"
        "/delete\\_rule <id> — smaže pravidlo\n"
        "/order — pořadí pravidel\n"
        "/reorder <id> <pozice> — změní pořadí\n\n"
        "*Bezpečnost*\n"
        "/rollback — obnoví předchozí verzi feedu\n"
        "/dryrun — simulace bez uložení\n"
        "/history — log zpracování\n"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


@authorized_only
async def cmd_set_feed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Použití: /set_feed <url>")
        return
    url = context.args[0].strip()
    if not url.startswith("http"):
        await update.message.reply_text("❌ Neplatná URL — musí začínat http:// nebo https://")
        return
    await set_config("source_feed_url", url)
    await update.message.reply_text(f"✅ Zdrojový feed nastaven:\n`{url}`", parse_mode="Markdown")


@authorized_only
async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    feed_url = config.SOURCE_FEED_URL or await get_config("source_feed_url") or "není nastaven"
    logs = await get_feed_log(limit=1)
    last = logs[0] if logs else None

    lines = [
        "*Stav FeedBotu*",
        f"Zdroj: `{feed_url}`",
        f"Feed endpoint: {config.BASE_URL}/feed.xml",
    ]
    if last:
        lines += [
            f"\n*Poslední zpracování:*",
            f"Čas: {last.timestamp}",
            f"Produktů vstup/výstup: {last.product_count_in} → {last.product_count_out}",
            f"Pravidel aplikováno: {last.rules_applied}",
            f"Doba: {last.duration_ms} ms",
        ]
    else:
        lines.append("\nFeed ještě nebyl zpracován. Použij /refresh.")

    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


@authorized_only
async def cmd_refresh(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global _last_products
    await update.message.reply_text("⏳ Stahuji a zpracovávám feed...")
    try:
        result = await process_feed(dry_run=False)
        _last_products = []  # reset cache, will reload on next diagnostic command
        await update.message.reply_text(
            f"✅ Feed obnoven\n"
            f"Produktů: {result['product_count_in']} → {result['product_count_out']}\n"
            f"Pravidel: {result['rules_applied']}\n"
            f"Doba: {result['duration_ms']} ms"
        )
    except Exception as e:
        log.error("refresh_failed", error=str(e))
        await update.message.reply_text(f"❌ Chyba při obnově feedu:\n{e}")


@authorized_only
async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _last_products:
        await update.message.reply_text("Nejprve spusť /refresh.")
        return
    products = _last_products
    prices = []
    for p in products:
        try:
            prices.append(float(p.price.split()[0].replace(",", ".")))
        except Exception:
            pass
    avg_price = sum(prices) / len(prices) if prices else 0
    currency = _last_products[0].price.split()[-1] if _last_products else ""
    await update.message.reply_text(
        f"*Statistiky feedu*\n"
        f"Celkem produktů: {len(products)}\n"
        f"Průměrná cena: {avg_price:.2f} {currency}\n"
        f"Produktů s cenou: {len(prices)}",
        parse_mode="Markdown",
    )


@authorized_only
async def cmd_validate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _last_products:
        await update.message.reply_text("Nejprve spusť /refresh.")
        return
    result = validate_feed(_last_products)
    await update.message.reply_text(result.summary(), parse_mode="Markdown")


@authorized_only
async def cmd_dryrun(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global _last_products
    await update.message.reply_text("⏳ Simuluji zpracování feedu (dry run)...")
    try:
        result = await process_feed(dry_run=True)
        await update.message.reply_text(
            f"🔍 *Dry run výsledek*\n"
            f"Produktů: {result['product_count_in']} → {result['product_count_out']}\n"
            f"Pravidel: {result['rules_applied']}\n"
            f"Doba: {result['duration_ms']} ms\n\n"
            f"_Nic nebylo uloženo._",
            parse_mode="Markdown",
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Chyba:\n{e}")


@authorized_only
async def cmd_rollback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    backups = get_backups()
    if len(backups) < 2:
        await update.message.reply_text("❌ Není dostupná žádná záloha pro obnovení.")
        return
    # Most recent backup (index 0 is current, index 1 is previous)
    prev = backups[1]
    import shutil
    shutil.copy2(prev, config.OUTPUT_FEED)
    await update.message.reply_text(f"✅ Feed obnoven ze zálohy: `{prev.name}`", parse_mode="Markdown")


@authorized_only
async def cmd_history(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logs = await get_feed_log(limit=5)
    if not logs:
        await update.message.reply_text("Žádný záznam v historii.")
        return
    lines = ["*Historie zpracování*"]
    for entry in logs:
        lines.append(
            f"\n`{entry.timestamp}`\n"
            f"  {entry.product_count_in} → {entry.product_count_out} produktů | "
            f"{entry.rules_applied} pravidel | {entry.duration_ms} ms"
        )
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


# ---------------------------------------------------------------------------
# Title rules
# ---------------------------------------------------------------------------


@authorized_only
async def cmd_title(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or len(context.args) < 2:
        await update.message.reply_text("Použití: /title <product_id> <nový titulek>")
        return
    product_id = context.args[0]
    new_title = " ".join(context.args[1:])
    rule_id = await add_rule("set_title", {"product_id": product_id, "value": new_title},
                             f"Titulek produktu {product_id}: {new_title[:40]}")
    await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přidáno. Spusť /refresh.", parse_mode="Markdown")


@authorized_only
async def cmd_replace_title(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text.partition(" ")[2]
    if "|" not in text:
        await update.message.reply_text("Použití: /replace_title <hledat> | <náhrada>")
        return
    find, _, replace = text.partition("|")
    find, replace = find.strip(), replace.strip()
    rule_id = await add_rule("replace_title", {"find": find, "replace": replace},
                             f'Náhrada v titulcích: "{find}" → "{replace}"')
    await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přidáno. Spusť /refresh.", parse_mode="Markdown")


@authorized_only
async def cmd_prepend_title(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text.partition(" ")[2].strip()
    if not text:
        await update.message.reply_text("Použití: /prepend_title <text>")
        return
    rule_id = await add_rule("prepend_title", {"text": text}, f"Prefix titulků: {text}")
    await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přidáno. Spusť /refresh.", parse_mode="Markdown")


@authorized_only
async def cmd_append_title(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text.partition(" ")[2].strip()
    if not text:
        await update.message.reply_text("Použití: /append_title <text>")
        return
    rule_id = await add_rule("append_title", {"text": text}, f"Suffix titulků: {text}")
    await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přidáno. Spusť /refresh.", parse_mode="Markdown")


# ---------------------------------------------------------------------------
# Description rules
# ---------------------------------------------------------------------------


@authorized_only
async def cmd_description(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or len(context.args) < 2:
        await update.message.reply_text("Použití: /description <product_id> <nový popis>")
        return
    product_id = context.args[0]
    new_desc = " ".join(context.args[1:])
    rule_id = await add_rule("set_description", {"product_id": product_id, "value": new_desc},
                             f"Popis produktu {product_id}")
    await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přidáno. Spusť /refresh.", parse_mode="Markdown")


@authorized_only
async def cmd_replace_desc(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text.partition(" ")[2]
    if "|" not in text:
        await update.message.reply_text("Použití: /replace_desc <hledat> | <náhrada>")
        return
    find, _, replace = text.partition("|")
    find, replace = find.strip(), replace.strip()
    rule_id = await add_rule("replace_desc", {"find": find, "replace": replace},
                             f'Náhrada v popisech: "{find}" → "{replace}"')
    await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přidáno. Spusť /refresh.", parse_mode="Markdown")


@authorized_only
async def cmd_strip_html(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rule_id = await add_rule("strip_html_desc", {}, "Odstranění HTML z popisů")
    await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přidáno. Spusť /refresh.", parse_mode="Markdown")


# ---------------------------------------------------------------------------
# Exclusion rules
# ---------------------------------------------------------------------------


@authorized_only
async def cmd_exclude(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Použití: /exclude <product_id>")
        return
    product_id = context.args[0]
    rule_id = await add_rule("exclude_id", {"product_id": product_id},
                             f"Vyloučení produktu {product_id}")
    await update.message.reply_text(f"✅ Produkt `{product_id}` bude vyloučen (pravidlo #{rule_id}). Spusť /refresh.", parse_mode="Markdown")


@authorized_only
async def cmd_exclude_keyword(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Použití: /exclude_keyword <slovo>")
        return
    keyword = " ".join(context.args)
    rule_id = await add_rule("exclude_keyword", {"keyword": keyword},
                             f'Vyloučení dle klíčového slova: "{keyword}"')
    await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přidáno. Spusť /refresh.", parse_mode="Markdown")


@authorized_only
async def cmd_exclude_no_image(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rule_id = await add_rule("exclude_no_image", {}, "Vyloučení produktů bez obrázku")
    await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přidáno. Spusť /refresh.", parse_mode="Markdown")


@authorized_only
async def cmd_exclude_no_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rule_id = await add_rule("exclude_no_price", {}, "Vyloučení produktů bez ceny")
    await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přidáno. Spusť /refresh.", parse_mode="Markdown")


@authorized_only
async def cmd_exclusions(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    exclusion_types = {"exclude_id", "exclude_keyword", "exclude_no_image", "exclude_no_price"}
    rules = [r for r in await get_rules() if r.type in exclusion_types]
    if not rules:
        await update.message.reply_text("Žádná aktivní vyloučení.")
        return
    lines = ["*Aktivní vyloučení:*"] + [_fmt_rule(r) for r in rules]
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


@authorized_only
async def cmd_include(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Použití: /include <rule_id>")
        return
    try:
        rule_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ rule_id musí být číslo.")
        return
    deleted = await delete_rule(rule_id)
    if deleted:
        await update.message.reply_text(f"✅ Vyloučení `#{rule_id}` odstraněno. Spusť /refresh.", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ Pravidlo `#{rule_id}` nenalezeno.", parse_mode="Markdown")


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------


@authorized_only
async def cmd_product(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Použití: /product <product_id>")
        return
    if not _last_products:
        await update.message.reply_text("Nejprve spusť /refresh.")
        return
    product_id = context.args[0]
    product = next((p for p in _last_products if p.id == product_id), None)
    if not product:
        await update.message.reply_text(f"❌ Produkt `{product_id}` nenalezen.", parse_mode="Markdown")
        return
    await update.message.reply_text(
        f"*Produkt {product.id}*\n"
        f"Titulek: {product.title}\n"
        f"Popis: {product.description[:200]}{'...' if len(product.description) > 200 else ''}\n"
        f"Cena: {product.price}\n"
        f"Dostupnost: {product.availability}\n"
        f"Obrázek: {product.image_link}\n"
        f"Odkaz: {product.link}",
        parse_mode="Markdown",
    )


@authorized_only
async def cmd_missing(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Použití: /missing <pole>\nPole: id, title, description, link, image_link, price, availability")
        return
    if not _last_products:
        await update.message.reply_text("Nejprve spusť /refresh.")
        return
    field_name = context.args[0].lower()
    missing = get_missing_field(_last_products, field_name)
    if missing is None:
        await update.message.reply_text(f"❌ Neznámé pole: {field_name}")
        return
    if not missing:
        await update.message.reply_text(f"✅ Všechny produkty mají pole `{field_name}`.", parse_mode="Markdown")
        return
    preview = "\n".join(f"• `{pid}`" for pid in missing[:20])
    more = f"\n...a {len(missing) - 20} dalších" if len(missing) > 20 else ""
    await update.message.reply_text(
        f"*Produkty bez pole `{field_name}`:*\n{preview}{more}",
        parse_mode="Markdown",
    )


@authorized_only
async def cmd_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Použití: /search <dotaz>")
        return
    if not _last_products:
        await update.message.reply_text("Nejprve spusť /refresh.")
        return
    query = " ".join(context.args).lower()
    results = [p for p in _last_products if query in p.title.lower()]
    if not results:
        await update.message.reply_text(f"Žádné výsledky pro: {query}")
        return
    lines = [f"*Výsledky hledání '{query}':*"]
    for p in results[:15]:
        lines.append(f"• `{p.id}` — {p.title}")
    if len(results) > 15:
        lines.append(f"...a {len(results) - 15} dalších")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


# ---------------------------------------------------------------------------
# Rule management
# ---------------------------------------------------------------------------


@authorized_only
async def cmd_rules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rules = await get_rules()
    if not rules:
        await update.message.reply_text("Žádná aktivní pravidla.")
        return
    lines = ["*Pravidla:*"] + [_fmt_rule(r) for r in rules]
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


@authorized_only
async def cmd_disable(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Použití: /disable <rule_id>")
        return
    try:
        rule_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ rule_id musí být číslo.")
        return
    found = await set_rule_enabled(rule_id, False)
    if found:
        await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` deaktivováno.", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ Pravidlo `#{rule_id}` nenalezeno.", parse_mode="Markdown")


@authorized_only
async def cmd_enable(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Použití: /enable <rule_id>")
        return
    try:
        rule_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ rule_id musí být číslo.")
        return
    found = await set_rule_enabled(rule_id, True)
    if found:
        await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` aktivováno.", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ Pravidlo `#{rule_id}` nenalezeno.", parse_mode="Markdown")


@authorized_only
async def cmd_delete_rule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Použití: /delete_rule <rule_id>")
        return
    try:
        rule_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ rule_id musí být číslo.")
        return
    deleted = await delete_rule(rule_id)
    if deleted:
        await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` smazáno.", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ Pravidlo `#{rule_id}` nenalezeno.", parse_mode="Markdown")


@authorized_only
async def cmd_order(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rules = await get_rules()
    if not rules:
        await update.message.reply_text("Žádná pravidla.")
        return
    lines = ["*Pořadí pravidel:*"]
    for r in rules:
        status = "✅" if r.enabled else "❌"
        lines.append(f"{r.position}. {status} `[{r.id}]` {r.type}")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


@authorized_only
async def cmd_reorder(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or len(context.args) < 2:
        await update.message.reply_text("Použití: /reorder <rule_id> <nová_pozice>")
        return
    try:
        rule_id = int(context.args[0])
        new_pos = int(context.args[1])
    except ValueError:
        await update.message.reply_text("❌ Obě hodnoty musí být čísla.")
        return
    found = await reorder_rule(rule_id, new_pos)
    if found:
        await update.message.reply_text(f"✅ Pravidlo `#{rule_id}` přesunuto na pozici {new_pos}.", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ Pravidlo `#{rule_id}` nenalezeno.", parse_mode="Markdown")
