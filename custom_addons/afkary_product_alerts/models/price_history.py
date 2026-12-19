from datetime import timedelta

from odoo import api, fields, models
from odoo.tools import SQL, split_every


class ProductPriceHistory(models.Model):
    """Public website price of each variant over time (one row per change)."""

    _name = "afkary.product.price.history"
    _description = "Product Website Price History"
    _order = "date desc, id desc"

    product_id = fields.Many2one("product.product", string="Variant", required=True, index=True, ondelete="cascade")
    product_tmpl_id = fields.Many2one(related="product_id.product_tmpl_id", store=True, index=True)
    website_id = fields.Many2one("website", required=True, ondelete="cascade")
    pricelist_id = fields.Many2one("product.pricelist", ondelete="set null")
    currency_id = fields.Many2one("res.currency", required=True)
    price = fields.Monetary(required=True)
    date = fields.Datetime(required=True, default=fields.Datetime.now, index=True)

    _lookup_idx = models.Index("(product_id, website_id, date DESC)")

    @api.model
    def _last_prices(self, website, product_ids):
        if not product_ids:
            return {}
        self.flush_model()
        self.env.cr.execute(SQL(
            """SELECT DISTINCT ON (product_id) product_id, price, currency_id
                 FROM afkary_product_price_history
                WHERE website_id = %s AND product_id = ANY(%s)
             ORDER BY product_id, date DESC, id DESC""",
            website.id, list(product_ids),
        ))
        return {pid: (price, cur) for pid, price, cur in self.env.cr.fetchall()}

    @api.model
    def _record(self, website, pricelist, prices):
        """Store the prices that changed. `prices`: {variant: (price, currency)}."""
        last = self._last_prices(website, [p.id for p in prices])
        vals_list = []
        for product, (price, currency) in prices.items():
            if price is None:
                continue
            previous = last.get(product.id)
            if previous and previous[1] == currency.id and currency.compare_amounts(previous[0], price) == 0:
                continue
            vals_list.append({
                "product_id": product.id, "website_id": website.id, "pricelist_id": pricelist.id,
                "currency_id": currency.id, "price": price,
            })
        if vals_list:
            self.sudo().create(vals_list)
        return len(vals_list)

    @api.model
    def _record_from_snapshots(self, website, pricelist, fiscal_position, variants, snapshots):
        """Engine side effect: reuse prices computed for alerts when they are the public ones."""
        if not variants:
            return
        Pricing = self.env["afkary.product.alert.pricing"]
        if pricelist != Pricing._default_pricelist(website) or \
                fiscal_position != Pricing._fiscal_position_for_partner(website, None):
            return
        prices = {}
        for variant in variants:
            snap = snapshots.get((website.id, pricelist.id, fiscal_position.id, "product.product", variant.id))
            if snap:
                prices[variant] = (snap["price"], snap["currency"])
        self._record(website, pricelist, prices)

    @api.model
    def _cron_snapshot(self):
        """Daily: public website price of every published variant, stored only when it changed."""
        Alert = self.env["afkary.product.alert"]
        Pricing = self.env["afkary.product.alert.pricing"]
        settings = Alert._afk_settings()
        websites = self.env["website"].sudo().search([])
        work = []
        for website in websites:
            domain = [("is_published", "=", True), ("sale_ok", "=", True),
                      ("website_id", "in", [False, website.id]),
                      ("company_id", "in", [False, website.company_id.id])]
            variant_ids = self.env["product.product"].sudo().with_company(website.company_id).search(domain).ids
            work.append((website, variant_ids))
        Alert._commit_progress(remaining=sum(len(v) for _w, v in work))
        for website, variant_ids in work:
            pricelist = Pricing._default_pricelist(website)
            fpos = Pricing._fiscal_position_for_partner(website, None)
            for batch in split_every(max(settings["batch_size"], 50), variant_ids):
                variants = self.env["product.product"].sudo().browse(batch)
                snaps = Pricing._get_snapshots(website, pricelist, fpos, variants)
                self._record(website, pricelist, {
                    v: (snaps[v.id]["price"], snaps[v.id]["currency"]) for v in variants
                })
                Alert._commit_progress(len(batch))

    @api.model
    def _cleanup(self):
        """Keep two years, but always the last point of each variant."""
        limit = fields.Datetime.now() - timedelta(days=730)
        self.env.cr.execute(SQL(
            """DELETE FROM afkary_product_price_history h
                WHERE h.date < %s
                  AND EXISTS (SELECT 1 FROM afkary_product_price_history n
                               WHERE n.product_id = h.product_id AND n.website_id = h.website_id
                                 AND n.date > h.date)""",
            limit,
        ))

    @api.model
    def _chart_data(self, website, variant, days=180):
        """Daily points for the product page chart: [{date, price}] (last price of each day
        a change happened), starting with the price in force `days` ago."""
        if not variant:
            return []
        since = fields.Datetime.now() - timedelta(days=days)
        self.flush_model()
        self.env.cr.execute(SQL(
            """WITH points AS (
                   (SELECT price, %(since)s::timestamp AS date
                      FROM afkary_product_price_history
                     WHERE website_id = %(website)s AND product_id = %(variant)s AND date < %(since)s
                  ORDER BY date DESC LIMIT 1)
                   UNION ALL
                   SELECT price, date
                     FROM afkary_product_price_history
                    WHERE website_id = %(website)s AND product_id = %(variant)s AND date >= %(since)s
               )
               SELECT DISTINCT ON (date::date) date::date, price
                 FROM points ORDER BY date::date, date DESC""",
            website=website.id, variant=variant.id, since=since,
        ))
        return [{"date": fields.Date.to_string(day), "price": price} for day, price in self.env.cr.fetchall()]
