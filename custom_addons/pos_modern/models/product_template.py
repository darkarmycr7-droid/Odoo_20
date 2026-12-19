from odoo import _, api, models
from odoo.exceptions import AccessError

# Upper bound on how many products one stock request may ask for: the POS only
# ever asks for the products currently on screen (at most ~100 per group).
STOCK_BATCH_LIMIT = 500


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    @api.model
    def _pos_modern_check_user(self):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Only Point of Sale users can do this."))

    @api.model
    def pos_modern_get_stock(self, config_id, template_ids):
        """On-hand quantity of storable products, in the POS warehouse.

        Returns {template_id: qty}. Non-storable products are left out, so the
        UI shows no stock badge for services and consumables.
        """
        self._pos_modern_check_user()
        config = self.env['pos.config'].browse(int(config_id)).exists()
        if not config:
            return {}
        config.check_access('read')
        ids = [int(i) for i in template_ids or [] if str(i).isdigit()][:STOCK_BATCH_LIMIT]
        templates = self.browse(ids).exists()
        templates.check_access('read')
        templates = templates.filtered('is_storable')
        if not templates:
            return {}
        ctx = {}
        if config.warehouse_id:
            ctx['warehouse_id'] = config.warehouse_id.id
        # Same access level as the core product info popup (no sudo).
        quantities = templates.with_context(**ctx).read(['qty_available'])
        return {row['id']: row['qty_available'] for row in quantities}
