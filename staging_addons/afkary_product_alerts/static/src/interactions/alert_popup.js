import { usePlugin } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { BootstrapInstance } from "@web/core/utils/bootstrap_plugin";
import { Interaction } from "@web/public/interaction";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

/** Shows a price with the website currency (symbol before or after). */
export function formatPrice(value, currency) {
    const amount = Number(value).toFixed(currency?.digits ?? 2);
    if (!currency?.symbol) {
        return amount;
    }
    return currency.position === "before"
        ? `${currency.symbol}\u00A0${amount}`
        : `${amount}\u00A0${currency.symbol}`;
}

/**
 * "Stay Updated on This Product" popup.
 *
 * One modal per page (server rendered, so translated with the page). Any element
 * with `data-afk-pa-open` opens it: the product page links ("price_drop",
 * "back_in_stock") and the bell on product cards ("card"). Clicks are caught at
 * the capture phase so a bell on a product card never opens the product link.
 */
export class ProductAlertPopup extends Interaction {
    static selector = "#wrapwrap";
    dynamicContent = {
        _root: { "t-on-click.capture": this.onClick },
    };

    setup() {
        this.bootstrap = usePlugin(BootstrapInstance);
        this.modalEl = document.getElementById("afk_pa_modal");
        this.info = null;
        this.request = null;
    }

    start() {
        if (!this.modalEl) {
            return;
        }
        const q = (sel) => this.modalEl.querySelector(sel);
        this.els = {
            form: q(".afk_pa_form"),
            loading: q(".afk_pa_loading"),
            body: q(".afk_pa_body"),
            done: q(".afk_pa_done"),
            footer: q(".afk_pa_footer"),
            error: q(".afk_pa_error"),
            optPrice: q(".afk_pa_opt_price"),
            optStock: q(".afk_pa_opt_stock"),
            priceOption: q('.afk_pa_option[data-option="price_drop"]'),
            stockOption: q('.afk_pa_option[data-option="back_in_stock"]'),
            priceBox: q(".afk_pa_price_box"),
            target: q('input[name="target_price"]'),
            targetMsg: q(".afk_pa_target_msg"),
            targetError: q(".afk_pa_target_error"),
            digestRow: q(".afk_pa_digest_row"),
            digest: q('input[name="digest"]'),
            email: q('input[name="email"]'),
            whatsapp: q('input[name="whatsapp_number"]'),
            whatsappConsent: q('input[name="whatsapp_consent"]'),
            hp: q('input[name="website_hp"]'),
            submit: q(".afk_pa_submit"),
            submitLabel: q(".afk_pa_submit_label"),
            stop: q(".afk_pa_stop"),
        };
        this.defaultSubmitLabel = this.els.submitLabel.textContent;
        this.addListener(this.els.form, "submit", this.onSubmit);
        this.addListener(this.els.optPrice, "change", () => this.refresh());
        this.addListener(this.els.optStock, "change", () => this.refresh());
        this.addListener(this.els.target, "input", () => this.refresh());
        this.addListener(this.els.stop, "click", this.onStop);
    }

    text(cls) {
        return this.modalEl.querySelector(`.afk_pa_t_${cls}`)?.textContent.trim() || "";
    }

    toggle(el, show) {
        el?.classList.toggle("d-none", !show);
    }

    onClick(ev) {
        const trigger = ev.target.closest("[data-afk-pa-open]");
        if (!trigger || !this.modalEl) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        const mode = trigger.dataset.afkPaOpen;
        const templateId = parseInt(trigger.dataset.afkTemplateId) || 0;
        const productId = parseInt(trigger.dataset.productId || trigger.dataset.afkVariantId) || 0;
        if (!templateId && !productId) {
            return;
        }
        this.trigger = trigger;
        this.open({ templateId, productId, mode });
    }

    async open({ templateId, productId, mode }) {
        this.current = { templateId, productId, mode };
        this.toggle(this.els.loading, true);
        this.toggle(this.els.body, false);
        this.toggle(this.els.done, false);
        this.toggle(this.els.footer, false);
        this.toggle(this.els.error, false);
        this.bootstrap.getOrCreateInstance(window.Modal, this.modalEl).show();
        const request = rpc("/product-alerts/info", {
            product_template_id: templateId,
            product_id: productId || null,
        });
        this.request = request;
        let info;
        try {
            info = await this.waitFor(request);
        } catch {
            this.showError(this.text("network"));
            this.toggle(this.els.loading, false);
            this.toggle(this.els.body, true);
            return;
        }
        if (this.request !== request) {
            return; // another product was opened meanwhile
        }
        this.fill(info, mode);
    }

    fill(info, mode) {
        this.info = info;
        const q = (sel) => this.modalEl.querySelector(sel);
        const img = q(".afk_pa_product_img");
        img.src = info.image_url;
        img.alt = info.name;
        q(".afk_pa_product_name").textContent = info.name;
        q(".afk_pa_product_variant").textContent = info.variant_label || "";
        this.toggle(q(".afk_pa_product_any"), info.any_variant);
        q(".afk_pa_product_price").textContent = info.price_formatted
            ? (info.any_variant ? `${this.text("from")} ${info.price_formatted}` : info.price_formatted)
            : "";
        this.toggle(q(".afk_pa_stock_in"), info.sellable && info.available);
        this.toggle(q(".afk_pa_stock_out"), info.sellable && !info.available);

        const existing = info.existing || {};
        // A. price drop
        this.toggle(this.els.priceOption, info.types.price_drop && info.price !== null);
        this.els.optPrice.checked = Boolean(existing.price_drop) ||
            (info.types.price_drop && (mode === "price_drop" || (mode === "card" && info.available)));
        this.toggle(this.els.priceOption.querySelector(".afk_pa_following"), Boolean(existing.price_drop));
        this.els.target.value = existing.price_drop?.target_price ?? "";
        this.els.target.max = info.price ?? "";
        const symbol = info.currency?.symbol || "";
        const before = info.currency?.position === "before";
        q(".afk_pa_currency_before").textContent = before ? symbol : "";
        q(".afk_pa_currency_after").textContent = before ? "" : symbol;
        this.toggle(q(".afk_pa_currency_before"), before);
        this.toggle(q(".afk_pa_currency_after"), !before);
        this.toggle(this.els.digestRow, info.digest);
        this.els.digest.checked = existing.price_drop?.delivery_mode === "digest";

        // B. back in stock
        const canStock = info.types.back_in_stock && info.sellable;
        this.toggle(this.els.stockOption, canStock);
        this.els.optStock.disabled = info.available && !existing.back_in_stock;
        this.els.optStock.checked = Boolean(existing.back_in_stock) ||
            (canStock && !info.available && (mode === "back_in_stock" || mode === "card"));
        this.toggle(this.els.stockOption.querySelector(".afk_pa_hint_in"), info.available);
        this.toggle(this.els.stockOption.querySelector(".afk_pa_hint_out"), !info.available);
        this.toggle(this.els.stockOption.querySelector(".afk_pa_following"), Boolean(existing.back_in_stock));
        this.els.stockOption.classList.toggle("afk_pa_option_disabled", this.els.optStock.disabled);

        // contact
        const loggedIn = info.logged_in;
        this.toggle(q(".afk_pa_contact_user"), loggedIn && Boolean(info.email_masked));
        q(".afk_pa_email_masked").textContent = info.email_masked || "";
        this.toggle(q(".afk_pa_contact_guest"), !loggedIn || !info.email_masked);
        this.toggle(q(".afk_pa_whatsapp"), info.whatsapp);

        const following = Object.keys(existing).length > 0;
        this.els.submitLabel.textContent = following ? this.text("save") : this.defaultSubmitLabel;
        this.toggle(this.els.stop, following && loggedIn && Object.values(existing).some((e) => e.id));

        this.toggle(this.els.loading, false);
        this.toggle(this.els.body, true);
        this.toggle(this.els.footer, true);
        this.refresh();
    }

    refresh() {
        if (!this.info) {
            return;
        }
        const priceOn = this.els.optPrice.checked;
        this.toggle(this.els.priceBox, priceOn);
        this.els.priceOption.classList.toggle("afk_pa_option_on", priceOn);
        this.els.stockOption.classList.toggle("afk_pa_option_on", this.els.optStock.checked);
        const raw = this.els.target.value.replace(",", ".");
        const target = parseFloat(raw);
        const tooHigh = target > 0 && this.info.price !== null && target >= this.info.price;
        this.toggle(this.els.targetError, tooHigh);
        if (target > 0 && !tooHigh) {
            const tpl = this.modalEl.querySelector(".afk_pa_t_target").cloneNode(true);
            tpl.querySelector(".afk_pa_v").textContent = formatPrice(target, this.info.currency);
            this.els.targetMsg.replaceChildren(...tpl.childNodes);
        } else {
            this.els.targetMsg.textContent = tooHigh ? "" : this.text("any");
        }
        this.els.submit.disabled = !(this.els.optPrice.checked || this.els.optStock.checked) || tooHigh;
        this.toggle(this.els.error, false);
    }

    showError(message) {
        this.els.error.textContent = message;
        this.toggle(this.els.error, true);
    }

    async onSubmit(ev) {
        ev.preventDefault();
        if (!this.info || this.els.submit.disabled) {
            return;
        }
        const priceDrop = this.els.optPrice.checked && !this.els.priceOption.classList.contains("d-none");
        const backInStock = this.els.optStock.checked && !this.els.optStock.disabled;
        if (!priceDrop && !backInStock) {
            this.showError(this.text("choose"));
            return;
        }
        const needsEmail = !this.info.logged_in || !this.info.email_masked;
        const email = this.els.email.value.trim();
        if (needsEmail && !EMAIL_RE.test(email)) {
            this.showError(this.text("email"));
            this.els.email.focus();
            return;
        }
        this.els.submit.disabled = true;
        let result;
        try {
            result = await this.waitFor(rpc("/product-alerts/subscribe", {
                product_template_id: this.current.templateId,
                product_id: this.current.productId || null,
                price_drop: priceDrop,
                back_in_stock: backInStock,
                target_price: priceDrop ? this.els.target.value.replace(",", ".") : null,
                digest: priceDrop && this.els.digest.checked,
                email: needsEmail ? email : null,
                whatsapp_number: this.els.whatsapp.value.trim() || null,
                whatsapp_consent: this.els.whatsappConsent.checked,
                website_hp: this.els.hp.value,
                source: this.current.mode === "card" ? "product_card" : "product_page",
            }));
        } catch {
            result = { ok: false, error: this.text("network") };
        }
        this.els.submit.disabled = false;
        if (!result.ok) {
            this.showError(result.error || this.text("network"));
            return;
        }
        this.showDone(result);
        this.trigger?.classList.add("afk_pa_on");
    }

    showDone(result) {
        const q = (sel) => this.modalEl.querySelector(sel);
        const list = q(".afk_pa_done_messages");
        list.replaceChildren(...(result.messages || []).map((m) => {
            const li = document.createElement("li");
            li.textContent = m;
            return li;
        }));
        this.toggle(q(".afk_pa_done_title"), !result.needs_confirmation);
        this.toggle(q(".afk_pa_confirm_title"), result.needs_confirmation);
        this.toggle(q(".afk_pa_confirm_text"), result.needs_confirmation);
        this.toggle(q(".afk_pa_manage"), Boolean(result.manage_url));
        this.toggle(this.els.body, false);
        this.toggle(this.els.footer, false);
        this.toggle(this.els.done, true);
    }

    async onStop() {
        const existing = this.info?.existing || {};
        const ids = Object.values(existing).map((e) => e.id).filter(Boolean);
        try {
            await this.waitFor(Promise.all(ids.map((id) => rpc("/product-alerts/stop", { alert_id: id }))));
        } catch {
            this.showError(this.text("network"));
            return;
        }
        this.trigger?.classList.remove("afk_pa_on");
        this.bootstrap.getOrCreateInstance(window.Modal, this.modalEl).hide();
    }
}

registry.category("public.interactions").add("afkary_product_alerts.alert_popup", ProductAlertPopup);
