import re
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.tools import SQL
from odoo.tools.sql import escape_like_value

from ..tools import normalize_text, term_variants

# How many matching products are re-ranked for the header dropdown. The shop
# page (limit=None) always ranks the complete result set.
RANK_POOL = 300
POPULARITY_DAYS = 90

_UNESCAPE_LIKE = re.compile(r"\\(.)")


def afk_key_domain(env, field_name, search_term):
    """Domain matching one query word against a stored normalized search key.

    ``search_term`` may already be LIKE-escaped (website's search builder does
    that), so it is unescaped before normalization and escaped again after.
    The word, its Arabic article-less form and its configured synonyms are
    OR-ed together.
    """
    raw = _UNESCAPE_LIKE.sub(r"\1", search_term or "")
    synonym_map = env["afkary.search.synonym"]._get_synonym_map()
    patterns = []
    for variant in term_variants(raw):
        patterns.append(variant)
        patterns.extend(synonym_map.get(variant, ()))
    patterns = list(dict.fromkeys(p for p in patterns if p))
    if not patterns:
        return Domain.FALSE
    return Domain.OR(
        [Domain(field_name, "ilike", escape_like_value(pattern)) for pattern in patterns]
    )


def _installed_lang_codes(env):
    return [code for code, _name in env["res.lang"].get_installed()]


class ProductTemplate(models.Model):
    _inherit = "product.template"

    afk_search_key = fields.Char(
        string="Search Key",
        compute="_compute_afk_search_keys",
        store=True,
        index="trigram",
        readonly=True,
        copy=False,
        help="Normalized product, category and visible tag names in every installed language, "
        "plus internal references and barcodes. Used by the Afkary smart search.",
    )
    afk_name_key = fields.Char(
        string="Name Key",
        compute="_compute_afk_search_keys",
        store=True,
        readonly=True,
        copy=False,
        help="Normalized product names, one line per language (relevance ranking).",
    )
    # Not stored: "/shop?order=afk_units_sold desc" is sorted live in SQL, see
    # _order_field_to_sql. The figure itself is for internal users only.
    afk_units_sold = fields.Float(
        string="Units Sold (90 days)",
        compute="_compute_afk_units_sold",
        digits="Product Unit",
        groups="base.group_user",
        help="Units in orders confirmed over the last 90 days. Sorts the shop by best sellers.",
    )

    def _compute_afk_units_sold(self):
        popularity = self._afk_popularity()
        for template in self:
            template.afk_units_sold = popularity.get(template.id, 0.0)

    def _order_field_to_sql(self, table, field_expr, direction, nulls):
        if field_expr != "afk_units_sold":
            return super()._order_field_to_sql(table, field_expr, direction, nulls)
        # Same figure as _afk_popularity, aggregated once and joined. The date
        # is cut to the minute so that repeated calls build the same join.
        since = fields.Datetime.now().replace(second=0) - timedelta(days=POPULARITY_DAYS)
        query = table._query
        alias = query.make_alias(table._alias, "afk_units_sold")
        query.add_join(
            "LEFT JOIN",
            alias,
            SQL(
                """(
                    SELECT product.product_tmpl_id, SUM(line.product_uom_qty) AS qty
                      FROM sale_order_line line
                      JOIN sale_order so ON so.id = line.order_id
                      JOIN product_product product ON product.id = line.product_id
                     WHERE so.state = 'sale' AND so.date_order >= %s
                  GROUP BY product.product_tmpl_id
                )""",
                since,
            ),
            SQL("%s = %s", SQL.identifier(alias, "product_tmpl_id"), table.id),
        )
        units_sold = SQL.identifier(alias, "qty")
        query._order_groupby.append(units_sold)
        return SQL("COALESCE(%s, 0) %s %s", units_sold, direction, nulls)

    @api.depends(
        "name",
        "product_variant_ids.default_code",
        "product_variant_ids.barcode",
        "public_categ_ids.name",
        "public_categ_ids.parent_id.name",
        "public_categ_ids.parent_id.parent_id.name",
        "product_tag_ids.name",
        "product_tag_ids.visible_to_customers",
    )
    def _compute_afk_search_keys(self):
        langs = _installed_lang_codes(self.env)
        for template in self:
            names, extra = [], []
            for lang in langs:
                localized = template.with_context(lang=lang)
                names.append(normalize_text(localized.name))
                # Parent categories too: "Kids & Toys" finds products of "Toys".
                categories = localized.public_categ_ids.parents_and_self
                extra.extend(normalize_text(categ.name) for categ in categories)
                extra.extend(
                    normalize_text(tag.name)
                    for tag in localized.product_tag_ids
                    if tag.visible_to_customers
                )
            variants = template.with_context(active_test=False).product_variant_ids
            extra.extend(normalize_text(code) for code in variants.mapped("default_code"))
            extra.extend(normalize_text(code) for code in variants.mapped("barcode"))
            names = list(dict.fromkeys(n for n in names if n))
            extra = list(dict.fromkeys(e for e in extra if e and e not in names))
            template.afk_name_key = "\n".join(names) or False
            template.afk_search_key = " | ".join(names + extra) or False

    # ------------------------------------------------------------------
    # Website search integration
    # ------------------------------------------------------------------

    @api.model
    def _search_get_detail(self, website, order, options):
        detail = super()._search_get_detail(website, order, options)
        native_extra = detail.get("search_extra")

        def extra(env, search_term):
            domain = afk_key_domain(env, "afk_search_key", search_term)
            if native_extra:
                domain = Domain.OR([domain, native_extra(env, search_term)])
            return domain

        detail["search_extra"] = extra
        return detail

    def _search_fetch(self, search_detail, search, offset, limit, order):
        """Rank results by relevance instead of the plain sort order.

        Only done when the caller asked for it (context key ``afk_relevance``):
        the header autocomplete, and the shop page when no explicit sort order
        was chosen by the customer.
        """
        if not (search and self.env.context.get("afk_relevance")):
            return super()._search_fetch(search_detail, search, offset, limit, order)
        domain = self._search_build_domain(
            search_detail["base_domain"],
            search,
            search_detail["search_fields"],
            search_detail.get("search_extra"),
        )
        model = self.sudo() if search_detail.get("requires_sudo") else self
        pool_limit = None if limit is None else max(RANK_POOL, (offset or 0) + limit)
        candidates = model.search(domain, order=search_detail.get("order", order), limit=pool_limit)
        if pool_limit and len(candidates) == pool_limit:
            count = model.search_count(domain)
        else:
            count = len(candidates)
        ranked = candidates._afk_rank(search)
        start = offset or 0
        results = ranked[start:start + limit] if limit else ranked[start:]
        return results.with_context(search_term=search), count

    def _afk_rank(self, search):
        """Return self sorted by relevance to ``search`` (stable for ties)."""
        query = normalize_text(search)
        if not self or not query:
            return self
        words = query.split()
        word_start = re.compile(r"(?:^|[\s\-/(])" + re.escape(query))
        popularity = self._afk_popularity()
        variant_codes = {}
        for variant in self.with_context(active_test=False).product_variant_ids:
            variant_codes.setdefault(variant.product_tmpl_id.id, set()).update(
                normalize_text(code) for code in (variant.default_code, variant.barcode) if code
            )

        def score(template):
            names = (template.afk_name_key or "").split("\n")
            if query in variant_codes.get(template.id, ()):
                return 100
            if any(name == query for name in names):
                return 90
            if any(name.startswith(query) for name in names):
                return 80
            if any(word_start.search(name) for name in names):
                return 60
            if any(query in name for name in names):
                return 40
            if words and any(all(word in name for word in words) for name in names):
                return 30
            return 0

        keyed = [
            (-score(template), -popularity.get(template.id, 0.0), index, template.id)
            for index, template in enumerate(self)
        ]
        keyed.sort()
        return self.browse([key[3] for key in keyed])

    def _afk_popularity(self):
        """Units sold per template over the last POPULARITY_DAYS days (confirmed orders)."""
        if not self:
            return {}
        since = fields.Datetime.now() - timedelta(days=POPULARITY_DAYS)
        groups = self.env["sale.order.line"].sudo()._read_group(
            [
                ("product_id.product_tmpl_id", "in", self.ids),
                ("order_id.state", "=", "sale"),
                ("order_id.date_order", ">=", since),
            ],
            ["product_id"],
            ["product_uom_qty:sum"],
        )
        popularity = {}
        for product, qty in groups:
            template_id = product.product_tmpl_id.id
            popularity[template_id] = popularity.get(template_id, 0.0) + (qty or 0.0)
        return popularity

    # ------------------------------------------------------------------
    # Dropdown rows: old price and stock status
    # ------------------------------------------------------------------

    def _search_render_results(self, fetch_fields, mapping, icon, limit):
        results_data = super()._search_render_results(fetch_fields, mapping, icon, limit)
        sold_out_label = self.env._("Out of stock")
        for template, data in zip(self, results_data):
            if template._is_sold_out():
                data["price"] = Markup("%s<span class='afk_ss_stock'>%s</span>") % (
                    data.get("price") or "",
                    sold_out_label,
                )
        return results_data

    def _search_render_results_prices(self, mapping, combination_info):
        price = super()._search_render_results_prices(mapping, combination_info)
        if not price:
            return price
        old_amount = None
        if combination_info.get("has_discounted_price"):
            old_amount = combination_info.get("list_price")
        elif combination_info.get("compare_list_price"):
            old_amount = combination_info["compare_list_price"]
        if not old_amount:
            return price
        old_price = self.env["ir.qweb.field.monetary"].value_to_html(
            old_amount,
            {"display_currency": mapping["search_item_metadata"]["display_currency"]},
        )
        return Markup("<del class='afk_ss_old_price'>%s</del> %s") % (
            escape(old_price),
            escape(price),
        )
