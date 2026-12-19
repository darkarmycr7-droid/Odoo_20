import { patch } from "@web/core/utils/patch";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";

/**
 * +/- and remove buttons on each cart line.
 *
 * They select the line and then go through the same code path as the numpad
 * (`_setValue` / `_showDecreaseQuantityPopup`), so every rule other modules
 * add there (pos_hr restrictions, refunds, combos, loyalty...) still applies.
 */
patch(OrderSummary.prototype, {
    modernCanEditLine(line) {
        const order = this.currentOrder;
        return Boolean(
            order &&
                !order.finalized &&
                !order.isRefund &&
                !line.combo_parent_id &&
                !line.refunded_orderline_id &&
                !line.is_reward_line &&
                !line.isTipLine() &&
                !line.isServiceFeeLine()
        );
    },

    modernCanRemove(line) {
        return !(this.pos.accessRight.disableBackSpaceButton && !line.isDirty());
    },

    _modernSelect(line) {
        const order = this.currentOrder;
        if (!line.isSelected()) {
            this.pos.selectOrderLine(order, line);
        }
        this.numberBuffer.reset();
        this.pos.numpadMode = "quantity";
    },

    async _modernDecreaseWithApproval() {
        // Same flow as typing a lower quantity on the numpad.
        await this._showDecreaseQuantityPopup();
        const selected = this.currentOrder.getSelectedOrderline();
        if (selected && selected.getQuantity() === 0) {
            this._setValue("remove");
        }
    },

    async modernChangeQty(line, delta) {
        this._modernSelect(line);
        if (delta < 0 && this.pos.disallowLineQuantityChange()) {
            return this._modernDecreaseWithApproval();
        }
        const newQty = line.getQuantity() + delta;
        if (newQty <= 0) {
            return this.modernRemoveLine(line);
        }
        this._setValue(String(newQty));
    },

    async modernRemoveLine(line) {
        if (!this.modernCanRemove(line)) {
            return;
        }
        this._modernSelect(line);
        if (this.pos.disallowLineQuantityChange()) {
            return this._modernDecreaseWithApproval();
        }
        this._setValue("remove");
    },
});
