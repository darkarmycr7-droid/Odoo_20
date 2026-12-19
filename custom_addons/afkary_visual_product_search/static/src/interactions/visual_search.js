import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

const UPLOAD_TYPES = ["image/jpeg", "image/png", "image/webp"];
const SEND_SIDE = 1280; // px: plenty for recognition, quick to send from a phone
const THUMB_SIDE = 360;
const PREVIEW_KEY = "afk_vs_preview_";

/** Decode a picture in the browser, then redraw it as a JPEG on white (no transparency, no metadata). */
async function prepareImage(file) {
    const url = URL.createObjectURL(file);
    try {
        const img = new Image();
        img.src = url;
        await img.decode();
        const draw = (side, quality) => {
            const scale = Math.min(1, side / Math.max(img.naturalWidth, img.naturalHeight));
            const canvas = document.createElement("canvas");
            canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
            canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
            const context = canvas.getContext("2d");
            context.fillStyle = "#fff";
            context.fillRect(0, 0, canvas.width, canvas.height);
            context.drawImage(img, 0, 0, canvas.width, canvas.height);
            return { canvas, quality };
        };
        const big = draw(SEND_SIDE, 0.9);
        const blob = await new Promise((resolve) => big.canvas.toBlob(resolve, "image/jpeg", big.quality));
        const small = draw(THUMB_SIDE, 0.8);
        return {
            blob,
            preview: small.canvas.toDataURL("image/jpeg", small.quality),
            width: img.naturalWidth,
            height: img.naturalHeight,
        };
    } finally {
        URL.revokeObjectURL(url);
    }
}

/**
 * The "Find Products Using an Image" window, opened by any camera button.
 *
 * The photo is resized in the browser, sent once, and only a small preview
 * stays in this tab's session storage to show it above the results.
 */
export class VisualSearchDialog extends Interaction {
    static selector = ".afk_vs_dialog";
    dynamicContent = {
        _root: { "t-on-click": this.onClick, "t-on-keydown": this.onKeydown },
        // Capture: the search bar opens its phone search window on any click inside it.
        _document: { "t-on-click.capture": this.onDocumentClick },
        ".afk_vs_file": { "t-on-change": (ev) => this.pick(ev.target, "upload") },
        ".afk_vs_capture": { "t-on-change": (ev) => this.pick(ev.target, "camera") },
        ".afk_vs_drop": {
            "t-on-dragover.prevent": () => this.setDragging(true),
            "t-on-dragleave": () => this.setDragging(false),
            "t-on-drop.prevent": this.onDrop,
        },
        ".afk_vs_form": { "t-on-submit.prevent": this.submit },
    };

    setup() {
        this.maxBytes = Number(this.el.dataset.maxMb || 8) * 1024 * 1024;
        this.resultsUrl = this.el.dataset.resultsUrl || "/shop/visual-search";
        this.image = null;
        this.stream = null;
        this.busy = false;
        this.q = (selector) => this.el.querySelector(selector);
        document.body.classList.add("afk_vs_on");
        this.registerCleanup(() => {
            document.body.classList.remove("afk_vs_on", "afk_vs_lock");
            this.stopCamera();
        });
    }

    // ------------------------------------------------------------ open / close

    onDocumentClick(ev) {
        const triggerEl = ev.target.closest(".afk_vs_trigger");
        if (!triggerEl || this.el.contains(triggerEl)) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        // The phone search window is a Bootstrap modal: close it first.
        const modalEl = triggerEl.closest(".modal");
        if (modalEl) {
            const modal = window.Modal?.getInstance(modalEl);
            if (modal) {
                modal.hide();
            } else {
                modalEl.querySelector("[data-bs-dismiss='modal']")?.click();
            }
        }
        this.open(triggerEl);
    }

    open(triggerEl) {
        this.returnEl = triggerEl;
        this.el.hidden = false;
        document.body.classList.add("afk_vs_lock");
        browser.requestAnimationFrame(() => {
            this.el.classList.add("afk_vs_open");
            (this.q(".afk_vs_drop") || this.q(".afk_vs_camera_btn"))?.focus();
        });
    }

    close() {
        if (this.busy) {
            return;
        }
        this.stopCamera();
        this.el.classList.remove("afk_vs_open");
        this.el.hidden = true;
        document.body.classList.remove("afk_vs_lock");
        this.returnEl?.focus?.();
    }

    onKeydown(ev) {
        if (ev.key === "Escape") {
            ev.stopPropagation();
            this.close();
        } else if (ev.key === "Tab") {
            // Keep the focus inside the window.
            const focusable = [...this.el.querySelectorAll("button, input, [href], label[for]")].filter(
                (el) => !el.disabled && el.offsetParent !== null && !el.classList.contains("visually-hidden")
            );
            const first = focusable[0];
            const last = focusable.at(-1);
            if (ev.shiftKey && document.activeElement === first) {
                ev.preventDefault();
                last.focus();
            } else if (!ev.shiftKey && document.activeElement === last) {
                ev.preventDefault();
                first.focus();
            }
        } else if (ev.key === "Enter" && ev.target.classList.contains("afk_vs_drop")) {
            this.q(".afk_vs_file").click();
        }
    }

    onClick(ev) {
        const actionEl = ev.target.closest("[data-action]");
        const action = actionEl?.dataset.action;
        if (action === "close") {
            this.close();
        } else if (action === "camera") {
            this.openCamera();
        } else if (action === "shoot") {
            this.shoot();
        } else if (action === "stop-camera") {
            this.stopCamera();
        } else if (action === "remove") {
            this.clearImage();
        }
    }

    // ------------------------------------------------------------- pictures

    setDragging(on) {
        this.q(".afk_vs_drop")?.classList.toggle("afk_vs_dragging", on);
    }

    onDrop(ev) {
        this.setDragging(false);
        const file = ev.dataTransfer?.files?.[0];
        if (file) {
            this.setFile(file, "upload");
        }
    }

    pick(inputEl, source) {
        const file = inputEl.files?.[0];
        inputEl.value = ""; // the same file can be picked again after "Remove"
        if (file) {
            this.setFile(file, source);
        }
    }

    async setFile(file, source) {
        this.showError("");
        if (source === "upload" && !UPLOAD_TYPES.includes(file.type)) {
            return this.showError(_t("This file type is not supported. Please use a JPG, PNG or WEBP photo."));
        }
        if (source === "camera" && file.type && !file.type.startsWith("image/")) {
            return this.showError(_t("This file is not a photo. Please try again."));
        }
        if (file.size > this.maxBytes * 3) {
            // Camera photos are made smaller before sending, but not huge files.
            return this.showError(
                _t("This photo is too large. Please use a photo smaller than %s MB.", this.maxBytes / 1048576)
            );
        }
        let prepared;
        try {
            prepared = await this.waitFor(prepareImage(file));
        } catch {
            return this.showError(_t("This photo could not be read. It may be damaged; please try another one."));
        }
        if (Math.min(prepared.width, prepared.height) < 64) {
            return this.showError(_t("This photo is too small to recognise anything. Please use a larger photo."));
        }
        if (!prepared.blob || prepared.blob.size > this.maxBytes) {
            return this.showError(
                _t("This photo is too large. Please use a photo smaller than %s MB.", this.maxBytes / 1048576)
            );
        }
        this.image = { ...prepared, source };
        this.q(".afk_vs_preview_img").src = prepared.preview;
        this.q(".afk_vs_preview").hidden = false;
        this.q(".afk_vs_pick").hidden = true;
        this.q(".afk_vs_submit").disabled = false;
        this.q(".afk_vs_submit").focus();
    }

    clearImage() {
        this.image = null;
        this.q(".afk_vs_preview").hidden = true;
        this.q(".afk_vs_pick").hidden = false;
        this.q(".afk_vs_submit").disabled = true;
        this.showError("");
    }

    async openCamera() {
        this.showError("");
        const media = browser.navigator.mediaDevices;
        const phone = browser.matchMedia("(pointer: coarse)").matches;
        if (phone || !media?.getUserMedia || !window.isSecureContext) {
            // Phones open their own camera app; it is also the fallback elsewhere.
            this.q(".afk_vs_capture").click();
            return;
        }
        try {
            this.stream = await this.waitFor(
                media.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 } }, audio: false })
            );
        } catch {
            this.stream = null;
            this.showError(
                _t("We couldn't open your camera. Check that this site may use it, or upload a photo instead.")
            );
            return;
        }
        const videoEl = this.q(".afk_vs_video");
        videoEl.srcObject = this.stream;
        this.q(".afk_vs_live").hidden = false;
        this.q(".afk_vs_pick").hidden = true;
        this.q(".afk_vs_shutter").focus();
    }

    async shoot() {
        const videoEl = this.q(".afk_vs_video");
        if (!videoEl.videoWidth) {
            return;
        }
        const canvas = document.createElement("canvas");
        canvas.width = videoEl.videoWidth;
        canvas.height = videoEl.videoHeight;
        canvas.getContext("2d").drawImage(videoEl, 0, 0);
        const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
        this.stopCamera();
        if (blob) {
            await this.setFile(new File([blob], "camera.jpg", { type: "image/jpeg" }), "camera");
        }
    }

    stopCamera() {
        this.stream?.getTracks().forEach((track) => track.stop());
        this.stream = null;
        const liveEl = this.q(".afk_vs_live");
        if (liveEl && !liveEl.hidden) {
            liveEl.hidden = true;
            this.q(".afk_vs_pick").hidden = !!this.image;
        }
    }

    showError(text) {
        const errorEl = this.q(".afk_vs_error");
        errorEl.textContent = text || "";
        errorEl.hidden = !text;
    }

    // --------------------------------------------------------------- search

    async submit() {
        if (!this.image || this.busy) {
            return;
        }
        this.busy = true;
        this.el.classList.add("afk_vs_busy");
        this.showError("");
        const body = new FormData();
        body.append("image", this.image.blob, "photo.jpg");
        body.append("source", this.image.source);
        body.append("mode", this.q("input[name='afk_vs_mode']:checked")?.value || "similar");
        body.append("message", this.q(".afk_vs_message")?.value || "");
        body.append("csrf_token", odoo.csrf_token);
        let answer = {};
        try {
            const response = await this.waitFor(fetch("/shop/visual-search/upload", { method: "POST", body }));
            answer = await this.waitFor(response.json().catch(() => ({})));
        } catch {
            answer = {};
        }
        this.busy = false;
        this.el.classList.remove("afk_vs_busy");
        if (!answer.token) {
            this.showError(answer.message || _t("Something went wrong while reading your photo. Please try again."));
            return;
        }
        try {
            browser.sessionStorage.setItem(PREVIEW_KEY + answer.token, this.image.preview);
        } catch {
            // Storage full or disabled: the results show without the thumbnail.
        }
        const url = new URL(this.resultsUrl, window.location.origin);
        url.searchParams.set("s", answer.token);
        window.location.assign(url.toString());
    }
}

/** "Products Similar to Your Image": results, filters and refinements, without sending the photo again. */
export class VisualSearchResults extends Interaction {
    static selector = ".afk_vs_page";
    dynamicContent = {
        _root: { "t-on-click": this.onClick },
        ".afk_vs_filters_body": { "t-on-change": this.onFilterChange },
        ".afk_vs_refine": { "t-on-submit.prevent": this.onRefine },
        ".afk_vs_mode_inline": { "t-on-change": this.onMode },
    };

    setup() {
        this.q = (selector) => this.el.querySelector(selector);
        this.token = new URLSearchParams(window.location.search).get("s") || "";
        this.filters = this.emptyFilters();
        this.offset = 0;
        this.message = null; // null: the words sent with the photo
        this.mode = null;
        this.request = 0;
    }

    emptyFilters() {
        return { categories: [], brands: [], colors: [], attributes: [], price_min: null, price_max: null, in_stock: false };
    }

    start() {
        if (!this.token) {
            this.showStart();
            return;
        }
        const preview = browser.sessionStorage.getItem(PREVIEW_KEY + this.token);
        if (preview) {
            const imgEl = this.q(".afk_vs_thumb_img");
            imgEl.src = preview;
            imgEl.hidden = false;
        }
        this.load(true);
    }

    showStart() {
        for (const selector of [".afk_vs_page_head", ".afk_vs_refine", ".afk_vs_body"]) {
            this.q(selector).hidden = true;
        }
        this.q(".afk_vs_start").hidden = false;
    }

    async load(reset) {
        const request = ++this.request;
        if (reset) {
            this.offset = 0;
        }
        this.q(".afk_vs_loading").hidden = false;
        this.q(".afk_vs_more").hidden = true;
        if (reset) {
            this.q(".afk_vs_grid").replaceChildren();
        }
        let result;
        try {
            result = await this.waitFor(
                rpc("/shop/visual-search/results", {
                    token: this.token,
                    filters: this.filters,
                    offset: this.offset,
                    message: this.message,
                    mode: this.mode,
                })
            );
        } catch {
            result = { error: true };
        }
        if (request !== this.request) {
            return; // a newer request is on its way
        }
        this.q(".afk_vs_loading").hidden = true;
        if (result.expired || result.error) {
            this.renderNotice("warning", [
                result.message || _t("Something went wrong. Please try again."),
            ], { showSearch: true });
            this.q(".afk_vs_body").hidden = true;
            this.q(".afk_vs_refine").hidden = true;
            return;
        }
        this.render(result, reset);
    }

    render(result, reset) {
        if (reset) {
            const observationsEl = this.q(".afk_vs_observations");
            observationsEl.replaceChildren();
            this.renderAt("afkary_visual_product_search.Observations", { rows: result.observations }, observationsEl);
            this.mode = result.mode;
            for (const inputEl of this.el.querySelectorAll("input[name='afk_vs_page_mode']")) {
                inputEl.checked = inputEl.value === result.mode;
            }
            const refineEl = this.q(".afk_vs_refine_input");
            if (document.activeElement !== refineEl) {
                refineEl.value = result.message || "";
            }
            const texts = [result.texts.notice, result.texts.unmet].filter(Boolean);
            if (result.quality?.length && (!result.total || result.notice)) {
                texts.push(_t("Tip: a sharp, well-lit photo of the product alone gives the best results."));
            }
            const empty = !result.total;
            const noMatch = ["no_match", "unrelated"].includes(result.notice);
            this.renderNotice(noMatch ? "warning" : "info", texts, {
                keyword: noMatch ? result.keyword : "",
                showSearch: noMatch,
            });
            this.q(".afk_vs_body").hidden = noMatch;
            this.renderFilters(result.facets);
            this.q(".afk_vs_count").textContent = result.total === 1
                ? _t("1 product")
                : _t("%s products", result.total);
            if (empty && !noMatch) {
                this.q(".afk_vs_grid").replaceChildren();
                const emptyEl = document.createElement("p");
                emptyEl.className = "afk_vs_empty";
                emptyEl.textContent = _t("No product matches these filters. Try removing some of them.");
                this.q(".afk_vs_grid").append(emptyEl);
            }
        }
        for (const card of result.cards) {
            this.renderAt("afkary_visual_product_search.Card", { card }, this.q(".afk_vs_grid"));
        }
        this.offset = result.next_offset ?? this.offset;
        this.q(".afk_vs_more").hidden = result.next_offset === null || result.next_offset === undefined;
    }

    renderNotice(kind, texts, { keyword = "", showSearch = false } = {}) {
        const noticeEl = this.q(".afk_vs_notice");
        noticeEl.replaceChildren();
        if (!texts.length) {
            return;
        }
        const shop = this.el.dataset.shopUrl || "/shop";
        this.renderAt("afkary_visual_product_search.Notice", {
            kind,
            texts,
            keyword,
            showSearch,
            keywordUrl: `${shop}?search=${encodeURIComponent(keyword)}`,
            shopUrl: shop,
        }, noticeEl);
    }

    renderFilters(facets) {
        const bodyEl = this.q(".afk_vs_filters_body");
        bodyEl.replaceChildren();
        this.renderAt("afkary_visual_product_search.Filters", { facets, filters: this.filters }, bodyEl);
        const active = this.activeFilterCount();
        this.q(".afk_vs_clear").hidden = !active;
        this.q(".afk_vs_filters_toggle").classList.toggle("afk_vs_has_filters", !!active);
    }

    activeFilterCount() {
        const f = this.filters;
        return f.categories.length + f.brands.length + f.colors.length + f.attributes.length
            + (f.price_min !== null) + (f.price_max !== null) + (f.in_stock ? 1 : 0);
    }

    // --------------------------------------------------------------- events

    onFilterChange(ev) {
        const inputEl = ev.target.closest("[data-filter]");
        if (!inputEl) {
            return;
        }
        const key = inputEl.dataset.filter;
        if (key === "in_stock") {
            this.filters.in_stock = inputEl.checked;
        } else if (key === "price_min" || key === "price_max") {
            const value = parseFloat(inputEl.value);
            this.filters[key] = Number.isFinite(value) && value >= 0 ? value : null;
        } else {
            const value = key === "colors" ? inputEl.value : Number(inputEl.value);
            const values = new Set(this.filters[key]);
            inputEl.checked ? values.add(value) : values.delete(value);
            this.filters[key] = [...values];
        }
        this.load(true);
    }

    onRefine() {
        this.message = this.q(".afk_vs_refine_input").value.trim();
        this.load(true);
    }

    onMode(ev) {
        this.mode = ev.target.value;
        this.load(true);
    }

    onClick(ev) {
        const actionEl = ev.target.closest("[data-action]");
        if (!actionEl) {
            return;
        }
        const cardEl = actionEl.closest(".afk_vs_card");
        const templateId = Number(cardEl?.dataset.templateId);
        const action = actionEl.dataset.action;
        if (action === "more") {
            this.load(false);
        } else if (action === "view") {
            this.logView(templateId);
        } else if (action === "add") {
            this.addToCart(actionEl, templateId);
        } else if (action === "clear-filters") {
            this.filters = this.emptyFilters();
            this.load(true);
        } else if (action === "show-filters") {
            this.el.classList.add("afk_vs_filters_open");
            this.q(".afk_vs_filters .afk_vs_close")?.focus();
        } else if (action === "hide-filters") {
            this.el.classList.remove("afk_vs_filters_open");
            this.q(".afk_vs_filters_toggle")?.focus();
        }
    }

    logView(templateId) {
        // The link is being followed: do not wait, and survive the page change.
        browser.navigator.sendBeacon?.(
            "/shop/visual-search/viewed",
            new Blob(
                [JSON.stringify({ jsonrpc: "2.0", params: { token: this.token, template_id: templateId } })],
                { type: "application/json" }
            )
        );
    }

    async addToCart(buttonEl, templateId) {
        const ids = (value) => (value ? value.split(",").map(Number) : []);
        buttonEl.disabled = true;
        try {
            await this.waitFor(
                this.services["cart"].add(
                    {
                        productTemplateId: templateId,
                        productId: Number(buttonEl.dataset.productId) || undefined,
                        ptavs: ids(buttonEl.dataset.ptavIds),
                        noVariantAttributeValues: ids(buttonEl.dataset.noVariantIds),
                        quantity: 1,
                        afk_visual: this.token,
                    },
                    { isConfigured: true, showQuantity: false }
                )
            );
        } finally {
            buttonEl.disabled = false;
        }
    }
}

registry.category("public.interactions").add("afkary_visual_product_search.dialog", VisualSearchDialog);
registry.category("public.interactions").add("afkary_visual_product_search.results", VisualSearchResults);
