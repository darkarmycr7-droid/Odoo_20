import { patch } from "@web/core/utils/patch";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";

// Banknote steps used to suggest "quick cash" amounts above the amount due.
const NOTE_STEPS = [5, 10, 20, 50, 100, 200, 500];

/**
 * Payment screen helpers for the modern layout.
 *
 * Only reads order totals and calls the screen's own methods
 * (addNewPaymentLine, selectPaymentLine, updateSelectedPaymentline), so the
 * payment flow, terminals and validation stay exactly as in core.
 */
patch(PaymentScreen.prototype, {
    get modernStats() {
        const order = this.currentOrder;
        const fmt = (amount) => this.pos.formatCurrency(amount);
        // Core keeps `change` with the opposite sign of the order total.
        const change = order.hasRemainingDue ? 0 : Math.abs(order.change);
        return {
            received: fmt(order.amountPaid),
            remaining: fmt(order.hasRemainingDue ? order.remainingDue : 0),
            change: fmt(change),
            hasRemaining: order.hasRemainingDue,
            hasChange: !this.pos.currency.isZero(change),
        };
    },

    get modernCashMethod() {
        return this.payment_methods_from_config.find((pm) => pm.type === "cash");
    },

    get modernCashLine() {
        return this.paymentLines.find((line) => line.payment_method_id.type === "cash");
    },

    /** Amount the cash line must reach to settle the order exactly. */
    get modernCashTarget() {
        const order = this.currentOrder;
        const line = this.modernCashLine;
        const target = (line ? line.getAmount() : 0) + (order.totalDue - order.amountPaid);
        return this.pos.currency.round(target);
    },

    get modernShowQuickCash() {
        return Boolean(this.modernCashMethod) && !this.isRefundOrder && this.modernCashTarget > 0;
    },

    /** Up to four round banknote amounts above the target. */
    get modernQuickCashAmounts() {
        const target = this.pos.currency.round(this.modernCashTarget);
        const amounts = new Set();
        for (const step of NOTE_STEPS) {
            const value = Math.ceil(target / step) * step;
            if (value > target) {
                amounts.add(value);
            }
            if (amounts.size >= 4) {
                break;
            }
        }
        return [...amounts].sort((a, b) => a - b);
    },

    /** Select (or create) the cash line, then set its amount like the numpad does. */
    async modernQuickCash(amount) {
        const cashMethod = this.modernCashMethod;
        if (!cashMethod) {
            return;
        }
        let line = this.modernCashLine;
        if (!line) {
            const added = await this.addNewPaymentLine(cashMethod);
            if (!added) {
                return;
            }
            line = this.modernCashLine;
        } else if (!line.isSelected()) {
            this.selectPaymentLine(line.uuid);
        }
        const value = amount === "exact" ? this.modernCashTarget : amount;
        const rounded = this.pos.currency.round(value);
        this.numberBuffer.set(String(rounded));
        this.updateSelectedPaymentline(rounded);
    },

    modernMethodIcon(paymentMethod) {
        if (paymentMethod.type === "cash") {
            return "payments";
        }
        if (paymentMethod.type === "pay_later") {
            return "person";
        }
        return paymentMethod.payment_method_type === "qr_code" ? "qr_code" : "credit_card";
    },

    formatModernAmount(amount) {
        return this.pos.formatCurrency(amount);
    },

    /** Payment method already used on this order (for the card highlight). */
    isModernMethodUsed(paymentMethod) {
        const method = paymentMethod.isProvider ? paymentMethod.paymentMethod : paymentMethod;
        return this.paymentLines.some((line) => line.payment_method_id.id === method?.id);
    },
});
