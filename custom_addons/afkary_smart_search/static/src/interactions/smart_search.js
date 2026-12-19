import { markup } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { utils as ui } from "@web/core/ui/ui_utils";
import { patch } from "@web/core/utils/patch";
import { renderToElement } from "@web/core/utils/render";
import { SearchBar } from "@website/snippets/s_searchbar/search_bar";

/**
 * Afkary smart search: additions to Odoo's native header search bar.
 *
 * Odoo still does the fetching (debounced RPC to /website/snippet/autocomplete,
 * stale responses dropped, arrow keys, Escape, Enter, the phone modal). This
 * patch changes the presentation and adds:
 * - its own dropdown (.afk_ss_menu) laid out per device: one-column list on
 *   phones, card grid on tablets, two panes on desktop (see SCSS);
 * - a panel when the empty box is focused: recent searches (this browser
 *   only), popular searches and top categories;
 * - a "See all results" action, a clear (×) button and a back button in the
 *   phone modal;
 * - a shorter typing delay (250 ms instead of 400 ms) and combobox ARIA.
 */

const RECENT_KEY = "afkary_smart_search.recent";
const RECENT_MAX = 6;
const TERM_MAX = 80;
const INPUT_DELAY = 250;
const VIEWPORT_MARGIN = 12;

let panelDataPromise = null;
let panelData = null;
let menuCounter = 0;

function cleanTerm(term) {
    return (term || "").replace(/\s+/g, " ").trim().slice(0, TERM_MAX);
}

export function readRecentSearches() {
    try {
        const value = JSON.parse(window.localStorage.getItem(RECENT_KEY) || "[]");
        return Array.isArray(value)
            ? value.filter((term) => typeof term === "string" && term).slice(0, RECENT_MAX)
            : [];
    } catch {
        return [];
    }
}

export function saveRecentSearch(term) {
    term = cleanTerm(term);
    if (!term) {
        return;
    }
    const lower = term.toLocaleLowerCase();
    const recent = readRecentSearches().filter((t) => t.toLocaleLowerCase() !== lower);
    recent.unshift(term);
    try {
        window.localStorage.setItem(RECENT_KEY, JSON.stringify(recent.slice(0, RECENT_MAX)));
    } catch {
        // Storage full or disabled (private mode): recent searches are optional.
    }
}

function clearRecentSearches() {
    try {
        window.localStorage.removeItem(RECENT_KEY);
    } catch {
        // ignore
    }
}

function fetchPanelData() {
    if (!panelDataPromise) {
        panelDataPromise = rpc("/afkary/search/panel", {})
            .then((data) => (panelData = data))
            .catch(() => {
                panelDataPromise = null;
                return { popular: [], trending: [], categories: [] };
            });
    }
    return panelDataPromise;
}

/** Server values are already escaped (and may contain highlight spans). */
function serverHtml(value) {
    return value ? markup(value) : "";
}

patch(SearchBar.prototype, {
    setup() {
        super.setup();
        this.afkEnabled = Boolean(this.limit);
        if (!this.afkEnabled) {
            return;
        }
        // Grouped data instead of website's server-rendered flat list.
        this.options.renderTemplate = false;
        this.afkMenuId = `afk_ss_menu_${++menuCounter}`;
        const inputContent = this.dynamicContent[".search-query"];
        const nativeClick = inputContent["t-on-click"];
        Object.assign(inputContent, {
            "t-on-input": this.debounced(this.onInput, INPUT_DELAY),
            "t-on-focus": this.afkOnFocus,
            "t-on-click": (ev) => {
                nativeClick.call(this, ev);
                this.afkOnFocus();
            },
            "t-att-aria-expanded": () => String(Boolean(this.hasDropdown)),
        });
        this.dynamicContent[".afk_ss_clear"] = {
            "t-on-click": this.afkOnClear,
            "t-att-class": () => ({ "d-none": !this.afkHasValue }),
        };
        this.dynamicContent[".afk_ss_back"] = { "t-on-click": this.afkCloseModal };
        Object.assign(this.dynamicContent._root, {
            "t-on-submit": () => saveRecentSearch(this.inputEl.value),
            "t-on-click": this.afkOnMenuClick,
            "t-on-mousedown": this.afkOnMenuMousedown,
        });
        this.dynamicContent._window = { "t-on-resize": this.afkPlaceMenu };
    },

    start() {
        super.start();
        if (!this.afkEnabled) {
            return;
        }
        const input = this.inputEl;
        input.setAttribute("role", "combobox");
        input.setAttribute("aria-autocomplete", "list");
        input.setAttribute("aria-controls", this.afkMenuId);
        if (!input.getAttribute("aria-label")) {
            input.setAttribute("aria-label", input.getAttribute("placeholder") || "Search");
        }
        input.setAttribute("enterkeyhint", "search");
        this.afkHasValue = Boolean(input.value);
        this.el.classList.add("afk_ss_form");
        const clearEl = renderToElement("afkary_smart_search.clear_button");
        this.insert(clearEl, input, "afterend");
        if (this.el.closest("#o_search_modal") && this.searchInputGroup) {
            const backEl = renderToElement("afkary_smart_search.back_button");
            this.insert(backEl, this.searchInputGroup, "afterbegin");
        }
    },

    async onInput() {
        if (this.afkEnabled) {
            this.afkHasValue = Boolean(this.inputEl.value);
            if (this.limit && this.inputEl.value.trim() && this.menuEl?.classList.contains("afk_ss_panel")) {
                this.renderLoading();
            }
        }
        await super.onInput();
        if (this.afkEnabled && !this.inputEl.value.trim() && this.afkInputHasFocus()) {
            await this.afkShowPanel();
        }
    },

    render(res) {
        if (!this.afkEnabled) {
            return super.render(res);
        }
        let menuEl = null;
        if (res && this.limit) {
            menuEl = this.renderAt("afkary_smart_search.results", this.afkResultValues(res), this.el)[0];
        }
        this.afkSwapMenu(menuEl);
    },

    renderLoading() {
        if (!this.afkEnabled) {
            return super.renderLoading();
        }
        const menuEl = this.renderAt(
            "afkary_smart_search.loading",
            { menuId: this.afkMenuId },
            this.el
        )[0];
        this.afkSwapMenu(menuEl);
    },

    /** Replace the current dropdown by menuEl (or close it when null). */
    afkSwapMenu(menuEl) {
        const prevMenuEl = this.menuEl;
        if (prevMenuEl) {
            this.services["public.interactions"].stopInteractions(prevMenuEl);
        }
        this.menuEl = menuEl;
        this.hasDropdown = Boolean(menuEl);
        prevMenuEl?.remove();
        this.afkPlaceMenu();
    },

    afkSearchUrl(term) {
        const action = this.el.getAttribute("action") || "/shop";
        const url = new URL(action, window.location.origin);
        url.searchParams.set("search", term);
        return url.pathname + url.search;
    },

    afkResultValues(res) {
        const groups = res.results || {};
        const productGroup = groups.product_template;
        const products = (productGroup?.data || []).map((data) => ({
            url: data.website_url,
            name: serverHtml(data.name),
            price: serverHtml(data.search_item_metadata),
            image: data.image_url,
        }));
        const sideGroups = Object.entries(groups)
            .filter(([key, group]) => key !== "product_template" && group.data?.length)
            .map(([key, group]) => ({
                key,
                name: group.groupName,
                items: group.data.map((data) => ({
                    url: data.website_url,
                    name: serverHtml(data.name),
                    meta: serverHtml(data.search_item_metadata),
                })),
            }));
        const search = this.inputEl.value.trim();
        const fuzzySearch = res.fuzzy_search || "";
        return {
            menuId: this.afkMenuId,
            search,
            fuzzySearch,
            fuzzyUrl: fuzzySearch ? this.afkSearchUrl(fuzzySearch) : "",
            hasResults: Boolean(products.length || sideGroups.length),
            products,
            sideGroups,
            productCount: productGroup?.searchCount || 0,
            allUrl: this.afkSearchUrl(fuzzySearch || search),
            popular: panelData?.popular || [],
        };
    },

    /** Keep a dropdown wider than its input inside the viewport (desktop). */
    afkPlaceMenu() {
        const menuEl = this.menuEl;
        if (!menuEl || !menuEl.isConnected) {
            return;
        }
        menuEl.style.translate = "";
        if (this.el.closest(".modal")) {
            return;
        }
        const rect = menuEl.getBoundingClientRect();
        const maxRight = window.innerWidth - VIEWPORT_MARGIN;
        let shift = 0;
        if (rect.right > maxRight) {
            shift = maxRight - rect.right;
        }
        if (rect.left + shift < VIEWPORT_MARGIN) {
            shift = VIEWPORT_MARGIN - rect.left;
        }
        if (shift) {
            menuEl.style.translate = `${Math.round(shift)}px 0`;
        }
    },

    afkInputHasFocus() {
        return document.activeElement === this.inputEl;
    },

    /** True when website replaces this input by its full-screen modal. */
    afkOpensModal() {
        if (this.el.closest(".modal")) {
            return false;
        }
        const group = this.searchInputGroup;
        return Boolean(
            group &&
                (ui.isSmall() ||
                    group.getBoundingClientRect().width < 280 ||
                    group.hasAttribute("data-force-modal-trigger"))
        );
    },

    afkOnFocus() {
        if (this.afkOpensModal()) {
            return;
        }
        fetchPanelData(); // warm up: also used by the "no results" state
        if (this.inputEl.value.trim() || this.hasDropdown) {
            return;
        }
        this.afkShowPanel();
    },

    async afkShowPanel() {
        const data = await this.waitFor(fetchPanelData());
        // The customer may have typed or left while the data was loading.
        if (this.inputEl.value.trim() || !this.afkInputHasFocus()) {
            return;
        }
        const values = {
            menuId: this.afkMenuId,
            recent: readRecentSearches().map((term) => ({ term, url: this.afkSearchUrl(term) })),
            popular: data.popular || [],
            trending: (data.trending || []).map((term) => ({ term, url: this.afkSearchUrl(term) })),
            categories: data.categories || [],
        };
        this.afkSwapMenu(this.renderAt("afkary_smart_search.panel", values, this.el)[0]);
    },

    afkOnClear() {
        this.inputEl.value = "";
        this.afkHasValue = false;
        this.render(null);
        this.updateButtonContent(0);
        this.inputEl.focus();
        this.afkShowPanel();
    },

    afkCloseModal() {
        const modalEl = this.el.closest(".modal");
        if (modalEl) {
            Modal.getOrCreateInstance(modalEl).hide();
        }
    },

    /**
     * Keep the focus in the input while a link or button of the dropdown is
     * pressed: otherwise the input's focusout closes the dropdown before the
     * click lands (Safari does not focus links on click).
     */
    afkOnMenuMousedown(ev) {
        if (this.menuEl?.contains(ev.target) && ev.target.closest("a, button")) {
            ev.preventDefault();
        }
    },

    /** Delegated clicks inside the dropdown. */
    afkOnMenuClick(ev) {
        if (!this.menuEl || !this.menuEl.contains(ev.target)) {
            return;
        }
        if (ev.target.closest(".afk_ss_clear_recent")) {
            ev.preventDefault();
            clearRecentSearches();
            this.inputEl.focus();
            this.afkShowPanel();
            return;
        }
        const link = ev.target.closest("a[href]");
        if (!link) {
            return;
        }
        // Remember what led to the click: the chosen term, or what was typed.
        saveRecentSearch(link.dataset.afkTerm || this.inputEl.value);
    },
});
