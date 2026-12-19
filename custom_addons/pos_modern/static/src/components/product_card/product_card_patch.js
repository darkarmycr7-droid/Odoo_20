import { patch } from "@web/core/utils/patch";
import { formatCurrency } from "@web/core/currency";
import { formatFloat } from "@web/core/utils/numbers";
import { ProductCard } from "@point_of_sale/app/components/product_card/product_card";
import { ProductTemplate } from "@point_of_sale/app/models/product_template";

// Below this on-hand quantity a product is flagged as "low stock".
const LOW_STOCK = 5;

patch(ProductCard.prototype, {
    setup() {
        super.setup(...arguments);
        // ProductCard is also rendered outside the cashier UI (e.g. self-order),
        // where the `pos` service does not exist: the extras simply stay hidden.
        this.modernPos = this.env.services.pos;
    },

    /** Show the modern extras only on the main product grid. */
    get modernEnabled() {
        return Boolean(
            this.modernPos?.config &&
                !this.props.isComboPopup &&
                this.props.product instanceof ProductTemplate
        );
    },

    /** Unit price with the order's pricelist, fiscal position and tax display setting. */
    get modernPrice() {
        const pos = this.modernPos;
        const product = this.props.product;
        const { pricelist, fiscalPosition } = pos.modernPricing;
        const details = product.getTaxDetails({ overridedValues: { pricelist, fiscalPosition } });
        const amount =
            pos.config.iface_tax_included === "total"
                ? details.total_included
                : details.total_excluded;
        return formatCurrency(amount, pos.config.currency_id.id);
    },

    get modernIsOffer() {
        return this.modernPos.isModernOffer(this.props.product);
    },

    get modernHasVariants() {
        return this.props.product.isConfigurable?.();
    },

    /** {qty, label, level} or null when stock is not tracked / not loaded yet. */
    get modernStock() {
        const qty = this.modernPos.getModernStock(this.props.product);
        if (qty === undefined) {
            return null;
        }
        const level = qty <= 0 ? "out" : qty <= LOW_STOCK ? "low" : "in";
        return {
            qty,
            level,
            label: formatFloat(qty, { digits: [69, 2], trailingZeros: false }),
        };
    },

    get modernCanToggleFavorite() {
        return !this.modernPos.accessRight.disableToggleFavorite;
    },

    onModernFavorite() {
        this.modernPos.toggleModernFavorite(this.props.product);
    },
});
