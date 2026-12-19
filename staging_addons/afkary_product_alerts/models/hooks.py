"""Event-driven part of the engine: flag the alerts concerned and wake the cron up.

The hooks only run one indexed UPDATE on afkary_product_alert; the price and
stock computation happens in the cron, outside of the user's transaction.
"""

from odoo import api, fields, models

PRICE_FIELDS = {"list_price", "taxes_id", "is_published", "website_published", "sale_ok", "active",
                "company_id", "website_id", "allow_out_of_stock_order", "is_storable", "type"}
VARIANT_FIELDS = {"active", "lst_price", "price_extra", "product_template_attribute_value_ids"}
PTAV_FIELDS = {"price_extra", "ptav_active", "exclude_for"}
ITEM_FIELDS = {"fixed_price", "price_markup", "price_discount", "price_surcharge", "price_round",
               "price_min_margin", "price_max_margin", "compute_price", "base", "base_pricelist_id",
               "applied_on", "product_tmpl_id", "product_id", "categ_id", "min_quantity", "date_start",
               "date_end", "pricelist_id", "active"}


class ProductTemplate(models.Model):
    _inherit = "product.template"

    afk_alert_count = fields.Integer(string="Alerts", compute="_compute_afk_alert_count")

    def _compute_afk_alert_count(self):
        counts = dict(self.env["afkary.product.alert"].sudo()._read_group(
            [("product_tmpl_id", "in", self.ids), ("state", "in", ("active", "paused", "pending"))],
            ["product_tmpl_id"], ["__count"],
        ))
        for template in self:
            template.afk_alert_count = counts.get(template, 0)

    def write(self, vals):
        res = super().write(vals)
        if PRICE_FIELDS & set(vals):
            self.env["afkary.product.alert"]._mark_dirty(template_ids=self.ids)
        return res

    def action_view_afk_alerts(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("afkary_product_alerts.action_product_alert")
        action["domain"] = [("product_tmpl_id", "=", self.id)]
        action["context"] = {"default_product_tmpl_id": self.id, "search_default_filter_live": 1}
        return action

    def action_view_afk_price_history(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("afkary_product_alerts.action_price_history")
        action["domain"] = [("product_tmpl_id", "=", self.id)]
        return action


class ProductProduct(models.Model):
    _inherit = "product.product"

    def write(self, vals):
        res = super().write(vals)
        if VARIANT_FIELDS & set(vals):
            self.env["afkary.product.alert"]._mark_dirty(template_ids=self.product_tmpl_id.ids)
        return res


class ProductTemplateAttributeValue(models.Model):
    _inherit = "product.template.attribute.value"

    def write(self, vals):
        res = super().write(vals)
        if PTAV_FIELDS & set(vals):
            self.env["afkary.product.alert"]._mark_dirty(template_ids=self.product_tmpl_id.ids)
        return res


class ProductPricelistItem(models.Model):
    _inherit = "product.pricelist.item"

    def _afk_mark(self):
        self.env["afkary.product.alert"]._mark_dirty(
            pricelist_ids=self.pricelist_id.ids, alert_type="price_drop"
        )

    @api.model_create_multi
    def create(self, vals_list):
        items = super().create(vals_list)
        items._afk_mark()
        return items

    def write(self, vals):
        pricelists = self.pricelist_id
        res = super().write(vals)
        if ITEM_FIELDS & set(vals):
            (self.pricelist_id | pricelists) and self.env["afkary.product.alert"]._mark_dirty(
                pricelist_ids=(self.pricelist_id | pricelists).ids, alert_type="price_drop")
        return res

    def unlink(self):
        pricelist_ids = self.pricelist_id.ids
        res = super().unlink()
        self.env["afkary.product.alert"]._mark_dirty(pricelist_ids=pricelist_ids, alert_type="price_drop")
        return res


class ResPartner(models.Model):
    _inherit = "res.partner"

    def write(self, vals):
        res = super().write(vals)
        if "specific_property_product_pricelist" in vals or "property_product_pricelist" in vals:
            alerts = self.env["afkary.product.alert"].sudo().search([
                ("partner_id", "in", self.ids), ("state", "=", "active"), ("alert_type", "=", "price_drop")])
            if alerts:
                alerts.write({"needs_check": True})
        return res


class StockMove(models.Model):
    _inherit = "stock.move"

    def _afk_mark(self):
        templates = self.product_id.product_tmpl_id.filtered("is_storable")
        if templates:
            self.env["afkary.product.alert"]._mark_dirty(template_ids=templates.ids, alert_type="back_in_stock")

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        moves._afk_mark()
        return moves

    def _action_cancel(self):
        res = super()._action_cancel()
        self._afk_mark()
        return res


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def action_confirm(self):
        res = super().action_confirm()
        self.env["afkary.product.alert.notification"]._attribute_orders(self.filtered(lambda o: o.state == "sale"))
        return res


class MailMail(models.Model):
    _inherit = "mail.mail"

    def _postprocess_sent_message(self, success_pids, success_emails, failure_reason=False, failure_type=None):
        notifications = self.env["afkary.product.alert.notification"].sudo().search(
            [("mail_id", "in", self.ids)]) if self.ids else False
        if notifications:
            notifications._on_mail_result(failure_type, failure_reason)
        return super()._postprocess_sent_message(
            success_pids, success_emails, failure_reason=failure_reason, failure_type=failure_type)
