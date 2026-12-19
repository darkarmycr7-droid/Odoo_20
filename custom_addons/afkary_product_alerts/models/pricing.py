"""Website price and availability, computed the way the shop computes them.

Everything the alert engine compares goes through this service, so that an
alert is only sent for a price or an availability the customer would really
see on the website:

* price: the pricelist rule of the customer's pricelist (quantity 1, the
  product's main unit), in the pricelist currency, with the product taxes
  mapped by the fiscal position and shown tax-included or tax-excluded like
  the website (`website_sale` `_get_additional_combination_info`);
* sellable: active, saleable, published on that website, same company,
  possible combination for a variant, not hidden by "prevent sale";
* available: sellable and not sold out (`_is_sold_out`, which uses the
  website's warehouse and the "continue selling" option).

Outside of a request (cron) nothing here depends on `request`.
"""

from odoo import api, models


class ProductAlertPricing(models.AbstractModel):
    _name = "afkary.product.alert.pricing"
    _description = "Product Alerts: website price and availability"

    # ------------------------------------------------------------------
    # Context
    # ------------------------------------------------------------------

    @api.model
    def _website_env(self, website):
        """Self with the website company and `website_id` in the context (sudo)."""
        return self.sudo().with_company(website.company_id).with_context(website_id=website.id)

    @api.model
    def _default_pricelist(self, website):
        """Pricelist a visitor without a session gets on this website (no GeoIP)."""
        self = self._website_env(website)  # noqa: PLW0642
        if not self.env["res.groups"]._is_feature_enabled("product.group_product_pricelist"):
            return self.env["product.pricelist"]
        website = website.with_env(self.env)
        pricelists = website.pricelist_ids.filtered(lambda pl: not pl.country_group_ids)
        return (pricelists or website.pricelist_ids).sorted()[:1]

    @api.model
    def _pricelist_for_partner(self, website, partner, fallback=None):
        """Pricelist the partner gets when logged in on this website.

        Same order as `website.get_pricelist_available` + `_get_and_cache_current_pricelist`:
        the partner's own pricelist when the website allows it, else the pricelist the
        customer had when subscribing (if still allowed), else the website default.
        """
        self = self._website_env(website)  # noqa: PLW0642
        if not self.env["res.groups"]._is_feature_enabled("product.group_product_pricelist"):
            return self.env["product.pricelist"]
        website = website.with_env(self.env)
        allowed = website.pricelist_ids
        if partner:
            own = partner.with_env(self.env).specific_property_product_pricelist
            if own and own._is_available_on_website(website):
                return own
        if fallback and fallback.exists() and fallback.active and fallback._is_available_on_website(website):
            return fallback.with_env(self.env)
        return self._default_pricelist(website) or allowed[:1]

    @api.model
    def _fiscal_position_for_partner(self, website, partner):
        self = self._website_env(website)  # noqa: PLW0642
        partner = partner or website.user_id.partner_id
        return self.env["account.fiscal.position"]._get_fiscal_position(partner.with_env(self.env))

    # ------------------------------------------------------------------
    # Snapshot
    # ------------------------------------------------------------------

    @api.model
    def _get_snapshots(self, website, pricelist, fiscal_position, records):
        """Price and availability of `records` (variants or templates) on `website`.

        :param records: `product.product` or `product.template` recordset (one model)
        :return: {record.id: {"price": float | None, "sellable": bool,
                  "available": bool, "currency": res.currency}}
            `price` is None when the website shows no price (not sellable,
            hidden by "prevent sale", or zero).
        """
        self = self._website_env(website)  # noqa: PLW0642
        website = website.with_env(self.env)
        pricelist = pricelist.with_env(self.env)
        fiscal_position = fiscal_position.with_env(self.env)
        currency = pricelist.currency_id or website.company_id.currency_id
        tax_setting = pricelist.tax_display or website.show_line_subtotals_tax_selection
        tax_display = "total_excluded" if tax_setting == "tax_excluded" else "total_included"

        result = {}
        for record in records.with_env(self.env):
            is_variant = record._name == "product.product"
            template = record.product_tmpl_id if is_variant else record
            sellable = self._is_sellable(website, record, template)
            price = None
            if sellable:
                price = self._compute_price(
                    website, pricelist, fiscal_position, currency, tax_display, record
                )
                if website._prevent_product_sale(record, currency.is_zero(price)):
                    sellable = False
                    price = None
                elif currency.is_zero(price):
                    price = None
            available = sellable and self._is_in_stock(record, template)
            result[record.id] = {
                "price": price,
                "sellable": sellable,
                "available": available,
                "currency": currency,
            }
        return result

    @api.model
    def _compute_price(self, website, pricelist, fiscal_position, currency, tax_display, record):
        if record._name == "product.product":
            record = record.with_context(
                **record._get_product_price_context(record.product_template_attribute_value_ids)
            )
        uom = record._get_main_uom()
        price, _rule_id = pricelist._get_product_price_rule(
            product=record, quantity=1.0, uom=uom, currency=currency
        )
        product_taxes = record.taxes_id._filter_taxes_by_company(website.company_id)
        if product_taxes:
            price = record._apply_taxes_to_price(
                price,
                currency,
                product_taxes=product_taxes,
                taxes=fiscal_position.map_tax(product_taxes),
                tax_display=tax_display,
                website=website,
            )
        return currency.round(price)

    @api.model
    def _is_sellable(self, website, record, template):
        if not (template.active and template.sale_ok and template.website_published):
            return False
        if template.company_id and template.company_id != website.company_id:
            return False
        if template.website_id and template.website_id != website:
            return False
        if record._name == "product.product":
            return record.active and template._is_combination_possible(
                record.product_template_attribute_value_ids
            )
        return bool(template._get_possible_variants())

    @api.model
    def _is_in_stock(self, record, template):
        if record._name == "product.product":
            return not record._is_sold_out()
        return any(
            not variant._is_sold_out() for variant in template._get_possible_variants()
        )
