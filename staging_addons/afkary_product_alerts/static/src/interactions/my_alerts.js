import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

/** "Add to cart" on My Product Alerts cards (portal and guest page). */
export class MyProductAlerts extends Interaction {
    static selector = ".afk_pa_cards";
    dynamicContent = {
        ".afk_pa_add_cart": { "t-on-click": this.locked(this.onAddToCart, true) },
        'button[value="remove"]': { "t-on-click": this.onRemove },
    };

    async onAddToCart(ev) {
        const btn = ev.currentTarget;
        const productId = parseInt(btn.dataset.productId) || 0;
        if (!productId) {
            // several variants: the customer chooses on the product page
            window.location.href = btn.dataset.productUrl;
            return;
        }
        try {
            await this.waitFor(rpc("/shop/cart/add", {
                product_template_id: parseInt(btn.dataset.productTemplateId),
                product_id: productId,
                quantity: 1,
            }));
        } catch {
            window.location.href = btn.dataset.productUrl;
            return;
        }
        window.location.href = "/shop/cart";
    }

    onRemove(ev) {
        const card = ev.currentTarget.closest(".afk_pa_card");
        card?.classList.add("afk_pa_card_leaving");
    }
}

registry.category("public.interactions").add("afkary_product_alerts.my_alerts", MyProductAlerts);
