import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";

/**
 * Lines that are not normal product sales and keep their own rules:
 * refunds, tips, global discounts, service fees and loyalty rewards.
 */
function isExempt(line) {
    return (
        line.qty < 0 ||
        line.refunded_orderline_id ||
        line.is_reward_line ||
        line.isTipLine() ||
        line.isGlobalDiscountLine() ||
        line.isServiceFeeLine()
    );
}

function invalidLineReason(line) {
    const product = line.product_id;
    // Weighed products (kg, g...) may sell less than 1 unit, but never 0.
    const qtyOk = product.to_weight ? line.qty > 0 : line.qty >= 1;
    if (!qtyOk) {
        return product.to_weight
            ? _t("quantity must be greater than 0")
            : _t("quantity must be at least 1");
    }
    // Items inside a combo are priced through their parent line.
    if (line.combo_parent_id) {
        return null;
    }
    const price = line.combo_line_ids?.length
        ? line.getAllLinesInCombo().reduce((sum, l) => sum + (l.price_unit || 0), 0)
        : line.price_unit;
    if (!(price > 0)) {
        return _t("price must be greater than 0");
    }
    return null;
}

patch(OrderPaymentValidation.prototype, {
    async isOrderValid(isForceValidate) {
        const problems = [];
        for (const line of this.order.getOrderlines()) {
            if (isExempt(line)) {
                continue;
            }
            const reason = invalidLineReason(line);
            if (reason) {
                problems.push(`• ${line.getFullProductName()}: ${reason}`);
            }
        }
        if (problems.length) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("Invalid order lines"),
                body: _t("This order cannot be validated:\n\n%s", problems.join("\n")),
            });
            return false;
        }
        return super.isOrderValid(...arguments);
    },
});
