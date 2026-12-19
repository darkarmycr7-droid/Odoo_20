import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { debounce } from "@web/core/utils/timing";

// Stock figures are refreshed when older than this (ms).
const STOCK_TTL = 60 * 1000;

/**
 * UI state and helpers for the modern POS layout.
 *
 * Nothing here changes how orders, prices or payments work: the extra filters
 * only narrow the list of products the core already decides to display.
 */
patch(PosStore.prototype, {
    async setup() {
        // Declared before super.setup() so they are part of the reactive store.
        this.modernFilter = null; // null | "favorites" | "offers"
        this.modernListView = false;
        this.modernStock = {}; // product.template id -> on-hand qty
        this._modernStockFetchedAt = new Map();
        this._modernStockQueue = new Set();
        this._modernFlushStock = debounce(() => this._modernFetchStock(), 250);
        await super.setup(...arguments);
    },

    // ------------------------------------------------------------------
    // Category sidebar filters
    // ------------------------------------------------------------------

    setModernFilter(filter) {
        this.modernFilter = this.modernFilter === filter ? null : filter;
        if (this.modernFilter) {
            this.selectedCategory = null;
        }
    },

    setSelectedCategory(categoryId) {
        this.modernFilter = null;
        return super.setSelectedCategory(...arguments);
    },

    /** Current pricelist/fiscal position used for display prices. */
    get modernPricing() {
        const order = this.getOrder();
        return {
            pricelist: order?.pricelist_id || this.config.pricelist_id,
            fiscalPosition: order?.fiscal_position_id,
        };
    },

    /** True when the active pricelist sells the product below its list price. */
    isModernOffer(product) {
        const { pricelist } = this.modernPricing;
        if (!pricelist || product.isCombo?.()) {
            return false;
        }
        const price = product.getPrice(pricelist, 1);
        const base = product.getPrice(false, 1);
        return price < base - 1e-6;
    },

    get productsToDisplay() {
        if (!this.modernFilter) {
            return super.productsToDisplay;
        }
        const predicate =
            this.modernFilter === "favorites"
                ? (p) => p.is_favorite
                : (p) => this.isModernOffer(p);
        let products = this.models["product.template"].filter(predicate);
        const searchWord = this.searchProductWord.trim();
        if (searchWord) {
            products = this.getProductsBySearchWord(searchWord, products);
        }
        return this.orderProductBySequenceAndFav(this.filterExcludedProducts(products));
    },

    get productToDisplayByCateg() {
        if (!this.modernFilter) {
            return super.productToDisplayByCateg;
        }
        const products = this.productsToDisplay;
        return products.length ? [["0", products]] : [];
    },

    get modernFavoriteCount() {
        return this.models["product.template"].filter((p) => p.is_favorite && p.canBeDisplayed)
            .length;
    },

    // ------------------------------------------------------------------
    // Favourites
    // ------------------------------------------------------------------

    /** Same mechanism and access rules as the core product info popup. */
    toggleModernFavorite(product) {
        if (this.accessRight.disableToggleFavorite) {
            return;
        }
        this.data.write("product.template", [product.id], {
            is_favorite: !product.is_favorite,
        });
    },

    // ------------------------------------------------------------------
    // Stock availability (on-hand qty in the POS warehouse)
    // ------------------------------------------------------------------

    /** Ask for the stock of these product templates (batched, cached). */
    requestModernStock(templates) {
        const now = Date.now();
        for (const product of templates) {
            if (!product.is_storable) {
                continue;
            }
            const fetchedAt = this._modernStockFetchedAt.get(product.id);
            if (!fetchedAt || now - fetchedAt > STOCK_TTL) {
                this._modernStockQueue.add(product.id);
            }
        }
        if (this._modernStockQueue.size) {
            this._modernFlushStock();
        }
    },

    /** Forget fetch times so the next request reloads (e.g. after a sale). */
    invalidateModernStock() {
        this._modernStockFetchedAt.clear();
    },

    async _modernFetchStock() {
        if (this.data.network.offline || !this._modernStockQueue.size) {
            return;
        }
        const ids = [...this._modernStockQueue];
        this._modernStockQueue.clear();
        const now = Date.now();
        ids.forEach((id) => this._modernStockFetchedAt.set(id, now));
        const result = await this.data.silentCall("product.template", "pos_modern_get_stock", [
            this.config.id,
            ids,
        ]);
        if (!result) {
            // Allow a retry on the next request.
            ids.forEach((id) => this._modernStockFetchedAt.delete(id));
            return;
        }
        for (const [id, qty] of Object.entries(result)) {
            this.modernStock[id] = qty;
        }
    },

    getModernStock(product) {
        return product.is_storable ? this.modernStock[product.id] : undefined;
    },
});
