from . import controllers
from . import models


def _post_init_hook(env):
    """Take over Odoo's own back-in-stock subscriptions and seed the price history."""
    Alert = env["afkary.product.alert"].sudo()
    for notification in env["product.stock.notification"].sudo().search([]):
        partner = notification.partner_id
        if not partner.email:
            continue
        try:
            with env.cr.savepoint():
                Alert._subscribe(
                    notification.website_id, notification.product_id.product_tmpl_id, notification.product_id,
                    alert_type="back_in_stock", partner=partner, source="import",
                )
                notification.unlink()
        except Exception:  # noqa: BLE001 product no longer sellable / already available
            continue
    cron = env.ref("afkary_product_alerts.ir_cron_price_history", raise_if_not_found=False)
    if cron:
        cron._trigger()
