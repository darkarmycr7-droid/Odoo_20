import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

const GAP = 12; // px between floating buttons

/**
 * Shopping assistant: a floating button and its panel.
 *
 * The browser only shows what the server answers. Adding to the cart goes
 * through the shop's own cart service, like the buttons of the shop.
 */
export class AiFinder extends Interaction {
    static selector = ".afk_finder";
    dynamicContent = {
        _root: {
            "t-att-class": () => ({
                afk_finder_open: this.isOpen,
                afk_finder_empty: this.isEmpty,
                afk_finder_busy: this.isBusy,
            }),
            "t-att-style": () => ({
                "--afk-finder-lift": `${this.lift}px`,
                "--afk-finder-shift": `${this.shift}px`,
            }),
            "t-on-click": this.onClick,
        },
        ".afk_finder_fab": { "t-att-aria-expanded": () => String(this.isOpen) },
        ".afk_finder_form": { "t-on-submit.prevent": () => this.ask(this.inputEl.value) },
        ".afk_finder_input": { "t-on-keydown": this.onInputKeydown },
        _document: { "t-on-keydown": this.onKeydown },
        _window: { "t-on-resize": this.debounced(this.updateLift, 150) },
    };

    setup() {
        this.isOpen = false;
        this.isEmpty = true;
        this.isBusy = false;
        this.isLoaded = false;
        this.request = 0; // a cleared conversation ignores the answer under way
        this.lift = 0;
        this.shift = 0;
        this.panelEl = this.el.querySelector(".afk_finder_panel");
        this.bodyEl = this.el.querySelector(".afk_finder_body");
        this.logEl = this.el.querySelector(".afk_finder_log");
        this.inputEl = this.el.querySelector(".afk_finder_input");
        this.suggestionsEl = this.el.querySelector(".afk_finder_suggestions");
        this.fabEl = this.el.querySelector(".afk_finder_fab");
    }

    start() {
        this.watchNeighbours();
    }

    // ------------------------------------------------------------- events

    onClick(ev) {
        const buttonEl = ev.target.closest("[data-action]");
        if (!buttonEl) {
            return;
        }
        const cardEl = buttonEl.closest(".afk_finder_card");
        const templateId = Number(cardEl?.dataset.templateId);
        const actions = {
            toggle: () => (this.isOpen ? this.close() : this.open()),
            close: () => this.close(),
            clear: () => this.clear(),
            suggest: () => this.ask(buttonEl.textContent),
            more: () => this.loadMore(buttonEl),
            similar: () => this.showSimilar(templateId, cardEl),
            view: () => this.logView(templateId),
            less: () => this.changeQuantity(cardEl, -1),
            plus: () => this.changeQuantity(cardEl, 1),
            add: () => this.addCard(buttonEl, cardEl, templateId),
        };
        actions[buttonEl.dataset.action]?.();
    }

    onInputKeydown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
            ev.preventDefault();
            this.ask(this.inputEl.value);
        }
    }

    onKeydown(ev) {
        if (this.isOpen && ev.key === "Escape" && !document.body.classList.contains("modal-open")) {
            this.close();
        }
    }

    // ------------------------------------------------------- open / close

    async open() {
        this.isOpen = true;
        this.updateContent();
        this.inputEl.focus({ preventScroll: true });
        if (this.isLoaded) {
            return;
        }
        this.isLoaded = true;
        try {
            const { suggestions = [], turns = [] } = await this.waitFor(rpc("/afkary/finder/start"));
            this.renderAt("afkary_ai_product_finder.Suggestions", { suggestions }, this.suggestionsEl);
            for (const { message, reply } of this.isEmpty ? turns : []) {
                if (message) {
                    this.renderAt("afkary_ai_product_finder.Question", { message }, this.logEl);
                }
                this.showReply(reply, { scroll: false });
            }
            this.bodyEl.scrollTop = this.bodyEl.scrollHeight;
        } catch {
            this.isLoaded = false; // tried again the next time the panel opens
        }
    }

    close() {
        this.isOpen = false;
        this.updateContent();
        this.fabEl.focus({ preventScroll: true });
    }

    async clear() {
        this.request++;
        this.isEmpty = true;
        this.isBusy = false;
        this.removeChildren(this.logEl, false);
        this.inputEl.value = "";
        this.updateContent();
        this.inputEl.focus({ preventScroll: true });
        await this.waitFor(rpc("/afkary/finder/clear"));
    }

    // ------------------------------------------------------- conversation

    async ask(message) {
        message = message.trim();
        if (!message || this.isBusy) {
            return;
        }
        this.inputEl.value = "";
        const { mainObject = "" } = document.documentElement.dataset;
        const pageProduct = mainObject.match(/^product\.template\((\d+),?\)$/);
        await this.converse(message, () =>
            rpc("/afkary/finder/ask", {
                message,
                page_template_id: pageProduct ? Number(pageProduct[1]) : null,
            })
        );
    }

    showSimilar(templateId, cardEl) {
        const name = cardEl.querySelector(".afk_finder_name").textContent.trim();
        return this.converse(_t("Similar to %s", name), () =>
            rpc("/afkary/finder/similar", { template_id: templateId })
        );
    }

    /** Show a question, wait for its answer, and put products in the cart if asked to. */
    async converse(message, fetchReply) {
        if (this.isBusy) {
            return;
        }
        const request = ++this.request;
        this.isBusy = true;
        this.isEmpty = false;
        this.renderAt("afkary_ai_product_finder.Question", { message }, this.logEl);
        const [loadingEl] = this.renderAt("afkary_ai_product_finder.Loading", {}, this.logEl);
        this.updateContent();
        this.bodyEl.scrollTop = this.bodyEl.scrollHeight;
        let reply;
        try {
            reply = await this.waitFor(fetchReply());
        } catch {
            reply = { text: _t("Something went wrong. Please try again in a moment.") };
        }
        if (request !== this.request) {
            return;
        }
        loadingEl.remove();
        this.showReply(reply);
        for (const item of reply.cart || []) {
            await this.waitFor(this.addToCart(item));
        }
        if (reply.cart?.length && !(await this.confirmAdded())) {
            this.showReply({ text: _t("This could not be added to your cart.") });
        }
        this.isBusy = false;
        this.updateContent();
    }

    showReply(reply, { scroll = true } = {}) {
        this.isEmpty = false;
        if (reply.text || reply.groups?.length) {
            if (reply.is_list) {
                // "The first one" now means the first of this list.
                for (const el of this.logEl.querySelectorAll(".afk_finder_number, .afk_finder_more")) {
                    el.remove();
                }
            }
            const [answerEl] = this.renderAt(
                "afkary_ai_product_finder.Answer",
                { reply: { groups: [], table: [], remaining: 0, ...reply } },
                this.logEl
            );
            if (scroll) {
                // Start of the answer at the top, with the question still in sight.
                const questionEl = answerEl.previousElementSibling || answerEl;
                const offset =
                    questionEl.getBoundingClientRect().top - this.bodyEl.getBoundingClientRect().top;
                this.bodyEl.scrollBy({ top: offset - 12, behavior: "smooth" });
            }
        }
        this.updateContent();
    }

    async loadMore(buttonEl) {
        buttonEl.disabled = true;
        try {
            const reply = await this.waitFor(rpc("/afkary/finder/more"));
            for (const { cards } of reply.groups || []) {
                const grids = buttonEl.parentElement.querySelectorAll(".afk_finder_grid");
                for (const card of cards) {
                    this.renderAt("afkary_ai_product_finder.Card", { card }, [...grids].at(-1));
                }
                [...grids].at(-1).classList.remove("afk_finder_single");
            }
            if (!reply.remaining) {
                buttonEl.remove();
            }
        } finally {
            buttonEl.disabled = false;
        }
    }

    logView(templateId) {
        // The link is being followed: do not wait, and survive the page change.
        browser.navigator.sendBeacon?.(
            "/afkary/finder/viewed",
            new Blob([JSON.stringify({ jsonrpc: "2.0", params: { template_id: templateId } })], {
                type: "application/json",
            })
        );
    }

    // --------------------------------------------------------------- cart

    changeQuantity(cardEl, step) {
        const inputEl = cardEl.querySelector(".afk_finder_quantity input");
        inputEl.value = Math.min(Math.max((parseInt(inputEl.value) || 1) + step, 1), 999);
    }

    async addCard(buttonEl, cardEl, templateId) {
        const ids = (value) => (value ? value.split(",").map(Number) : []);
        const quantityEl = cardEl.querySelector(".afk_finder_quantity input");
        buttonEl.disabled = true;
        await this.waitFor(
            this.addToCart({
                template_id: templateId,
                product_id: Number(buttonEl.dataset.productId) || undefined,
                ptav_ids: ids(buttonEl.dataset.ptavIds),
                no_variant_ids: ids(buttonEl.dataset.noVariantIds),
                quantity: Math.min(Math.max(parseInt(quantityEl?.value) || 1, 1), 999),
            })
        );
        await this.confirmAdded();
        buttonEl.disabled = false;
    }

    addToCart({ template_id, product_id, ptav_ids, no_variant_ids, quantity }) {
        return this.services["cart"].add(
            {
                productTemplateId: template_id,
                productId: product_id || undefined,
                ptavs: ptav_ids,
                noVariantAttributeValues: no_variant_ids,
                quantity,
                afk_finder: true,
            },
            { isConfigured: true, showQuantity: false }
        );
    }

    /** Say what the cart really accepted. Nothing is shown when it refused. */
    async confirmAdded() {
        const reply = await this.waitFor(rpc("/afkary/finder/added"));
        if (reply.text) {
            this.showReply(reply);
        }
        return !!reply.text;
    }

    // --------------------------------------------------------- neighbours

    /**
     * The support button and the live chat bubble use the same corner, and the
     * latter comes and goes: stay above whatever is really there.
     */
    async watchNeighbours() {
        const update = this.debounced(this.updateLift, 60);
        const observe = (el) => {
            const size = new ResizeObserver(update);
            size.observe(el);
            const place = new MutationObserver(update);
            place.observe(el, { attributeFilter: ["class", "style"] });
            this.registerCleanup(() => {
                size.disconnect();
                place.disconnect();
            });
        };
        const supportEl = document.querySelector(".afk_support");
        this.supportFabEl = supportEl?.querySelector(".afk_support_fab");
        if (this.supportFabEl) {
            observe(supportEl);
            this.addListener(this.supportFabEl, "transitionend", update);
        }
        this.updateLift();
        for (let attempt = 0; attempt < 30 && !this.bubblesEl; attempt++) {
            const rootEl = document.querySelector(".o-livechat-root");
            this.bubblesEl = rootEl?.shadowRoot?.querySelector(".o-mail-ChatHub-bubbles");
            if (this.bubblesEl) {
                observe(this.bubblesEl);
            } else {
                await this.waitFor(new Promise((resolve) => browser.setTimeout(resolve, 500)));
            }
        }
    }

    updateLift() {
        const fab = this.fabEl.getBoundingClientRect();
        if (!fab.height) {
            return;
        }
        const neighbours = [this.supportFabEl, this.bubblesEl]
            .map((el) => el?.getBoundingClientRect())
            .filter((rect) => rect?.height && rect.left < fab.right && rect.right > fab.left);
        const tops = neighbours.map((rect) => window.innerHeight - rect.top + GAP);
        // Line the circles up; `fab` already includes the current shift.
        const center = (rect) => (rect.left + rect.right) / 2;
        this.shift = neighbours.length
            ? Math.round(center(neighbours[0]) - center(fab) + this.shift)
            : 0;
        this.lift = Math.round(Math.min(Math.max(0, ...tops), window.innerHeight - fab.height - 80));
        this.updateContent();
    }
}

registry.category("public.interactions").add("afkary_ai_product_finder.finder", AiFinder);
