import { onMounted } from "@odoo/owl";
import { onWillRender } from "@web/owl2/utils";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { ModernCategorySidebar } from "@pos_modern/components/category_sidebar/category_sidebar";

ProductScreen.components = { ...ProductScreen.components, ModernCategorySidebar };

/** Lines a cashier discount may apply to (same exclusions as the numpad). */
function isDiscountableLine(line) {
    return (
        !line.combo_parent_id &&
        !line.refunded_orderline_id &&
        !line.is_reward_line &&
        !line.isTipLine() &&
        !line.isServiceFeeLine()
    );
}

patch(ProductScreen.prototype, {
    setup() {
        super.setup(...arguments);
        onMounted(() => {
            // Coming back from a sale: stock figures may have changed.
            this.pos.invalidateModernStock();
        });
        onWillRender(() => {
            if (this.pos.isSmallProductScreen) {
                return;
            }
            for (const [, products] of this.pos.productToDisplayByCateg) {
                this.pos.requestModernStock(products);
            }
        });
    },

    // ------------------------------------------------------------------
    // Product area toolbar
    // ------------------------------------------------------------------

    get modernTitle() {
        if (this.pos.modernFilter === "favorites") {
            return _t("Favourites");
        }
        if (this.pos.modernFilter === "offers") {
            return _t("Special Offers");
        }
        if (this.searchWord) {
            return _t('Results for "%s"', this.searchWord);
        }
        return this.pos.selectedCategory?.name || _t("All Products");
    },

    get modernProductCount() {
        return this.pos.productToDisplayByCateg.reduce((n, [, products]) => n + products.length, 0);
    },

    setModernView(listView) {
        this.pos.modernListView = listView;
    },

    // ------------------------------------------------------------------
    // Cart
    // ------------------------------------------------------------------

    get modernPartner() {
        return this.currentOrder?.getPartner();
    },

    get modernTotals() {
        const order = this.currentOrder;
        if (!order) {
            return null;
        }
        let gross = 0;
        let net = 0;
        for (const line of order.lines) {
            gross += line.priceExclNoDiscount;
            net += line.priceExcl;
        }
        const discount = gross - net;
        return {
            subtotal: this.pos.formatCurrency(gross),
            discount: discount > 0.000001 ? this.pos.formatCurrency(-discount) : false,
            tax: order.currencyAmountTaxes,
            total: order.currencyDisplayPriceIncl,
            items: this.items,
        };
    },

    get modernCanDiscount() {
        return !this.pos.accessRight.disableLinediscount;
    },

    modernSelectCustomer() {
        if (this.pos.accessRight.disablePartner) {
            return;
        }
        this.pos.selectPartner();
    },

    modernClearOrder() {
        return this.pos.onDeleteOrder(this.currentOrder);
    },

    /**
     * Discount (%) on the selected line, or on every line when none is selected.
     * Uses `pos.setDiscountFromUI`, exactly like the numpad "%" key.
     */
    async modernApplyDiscount() {
        const order = this.currentOrder;
        if (!order || order.isEmpty() || !this.modernCanDiscount) {
            return;
        }
        let selected = order.getSelectedOrderline();
        if (selected?.combo_parent_id) {
            selected = selected.combo_parent_id;
        }
        const lines = selected
            ? [selected].filter(isDiscountableLine)
            : order.lines.filter(isDiscountableLine);
        if (!lines.length) {
            return;
        }
        const value = await makeAwaitable(this.dialog, NumberPopup, {
            title: selected ? _t("Discount on selected line (%)") : _t("Discount on all lines (%)"),
            startingValue: selected ? selected.getDiscount() || "" : "",
        });
        if (value === undefined || value === null || value === "") {
            return;
        }
        const percent = parseFloat(String(value).replace(",", "."));
        if (isNaN(percent) || percent < 0 || percent > 100) {
            this.dialog.add(AlertDialog, {
                title: _t("Invalid discount"),
                body: _t("Enter a percentage between 0 and 100."),
            });
            return;
        }
        for (const line of lines) {
            await this.pos.setDiscountFromUI(line, percent);
        }
    },
});
