import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";
import { formatPrice } from "./alert_popup";

const SVG_NS = "http://www.w3.org/2000/svg";
const W = 600;
const H = 170;
const PAD = { top: 14, right: 12, bottom: 24, left: 12 };

function svg(tag, attrs = {}) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
        el.setAttribute(k, v);
    }
    return el;
}

/**
 * Price history on the product page: a step chart of the public website price
 * of the selected variant, loaded when the customer opens it and reloaded when
 * another variant is chosen.
 */
export class PriceHistory extends Interaction {
    static selector = ".afk_pa_follow";
    dynamicContent = {
        ".afk_pa_history_toggle": {
            "t-on-click": this.toggleOpen,
            "t-att-aria-expanded": () => String(this.isOpen),
        },
        ".afk_pa_history": { "t-att-class": () => ({ "d-none": !this.isOpen }) },
    };

    setup() {
        this.isOpen = false;
        this.loadedFor = null;
        this.toggleEl = this.el.querySelector(".afk_pa_history_toggle");
        this.panel = this.el.querySelector(".afk_pa_history");
    }

    start() {
        const productEl = this.el.closest(".js_product");
        if (productEl) {
            this.addListener(productEl, "product_changed", () => {
                if (this.isOpen) {
                    this.load();
                }
            });
        }
    }

    async toggleOpen() {
        this.isOpen = !this.isOpen;
        if (this.isOpen) {
            await this.load();
        }
    }

    async load() {
        const productId = parseInt(this.toggleEl?.dataset.productId) || 0;
        const templateId = parseInt(this.el.dataset.afkTemplateId) || 0;
        if (this.loadedFor === productId) {
            return;
        }
        let data;
        try {
            data = await this.waitFor(rpc("/product-alerts/price-history", {
                product_template_id: templateId,
                product_id: productId || null,
            }));
        } catch {
            return;
        }
        this.loadedFor = productId;
        this.render(data);
    }

    render(data) {
        const q = (sel) => this.panel.querySelector(sel);
        q(".afk_pa_history_days").textContent = data.days || "";
        const points = data.points || [];
        const prices = points.map((p) => p.price);
        const changed = new Set(prices).size > 1;
        this.panel.classList.toggle("afk_pa_history_flat", !changed);
        this.toggle(q(".afk_pa_history_empty"), !changed);
        this.toggle(q(".afk_pa_history_badge"), Boolean(data.is_lowest));
        q(".afk_pa_history_low").textContent = data.lowest || "";
        q(".afk_pa_history_high").textContent = data.highest || "";
        q(".afk_pa_history_now").textContent = data.current || "";
        const chart = q(".afk_pa_history_chart");
        chart.replaceChildren();
        if (!points.length) {
            return;
        }
        chart.append(this.draw(points, data.currency));
    }

    toggle(el, show) {
        el?.classList.toggle("d-none", !show);
    }

    draw(points, currency) {
        const times = points.map((p) => new Date(p.date + "T00:00:00").getTime());
        const prices = points.map((p) => p.price);
        let min = Math.min(...prices);
        let max = Math.max(...prices);
        if (min === max) {
            min = min * 0.9;
            max = max * 1.1 || 1;
        }
        const t0 = times[0];
        const t1 = Math.max(times[times.length - 1], t0 + 86400000);
        const x = (t) => PAD.left + ((t - t0) / (t1 - t0)) * (W - PAD.left - PAD.right);
        const y = (p) => PAD.top + (1 - (p - min) / (max - min)) * (H - PAD.top - PAD.bottom);

        // step line: a price stays until the next change
        let d = `M ${x(times[0])} ${y(prices[0])}`;
        for (let i = 1; i < points.length; i++) {
            d += ` H ${x(times[i])} V ${y(prices[i])}`;
        }
        const end = x(t1);
        d += ` H ${end}`;
        const area = `${d} V ${H - PAD.bottom} H ${x(times[0])} Z`;

        const root = svg("svg", {
            viewBox: `0 0 ${W} ${H}`, class: "afk_pa_svg", role: "img",
            "aria-label": `${formatPrice(min, currency)} – ${formatPrice(max, currency)}`,
            preserveAspectRatio: "none",
        });
        const defs = svg("defs");
        const grad = svg("linearGradient", { id: "afkPaGrad", x1: "0", y1: "0", x2: "0", y2: "1" });
        grad.append(svg("stop", { offset: "0%", "stop-color": "currentColor", "stop-opacity": "0.18" }));
        grad.append(svg("stop", { offset: "100%", "stop-color": "currentColor", "stop-opacity": "0" }));
        defs.append(grad);
        root.append(defs);
        for (const level of [min, max]) {
            root.append(svg("line", {
                x1: PAD.left, x2: W - PAD.right, y1: y(level), y2: y(level), class: "afk_pa_grid",
            }));
        }
        root.append(svg("path", { d: area, fill: "url(#afkPaGrad)", class: "afk_pa_area" }));
        root.append(svg("path", { d, class: "afk_pa_line", fill: "none" }));
        points.forEach((p, i) => {
            const dot = svg("circle", {
                cx: x(times[i]), cy: y(p.price), r: i === points.length - 1 ? 4.5 : 3,
                class: i === points.length - 1 ? "afk_pa_dot afk_pa_dot_now" : "afk_pa_dot",
            });
            const title = svg("title");
            title.textContent = `${new Date(times[i]).toLocaleDateString()} · ${formatPrice(p.price, currency)}`;
            dot.append(title);
            root.append(dot);
        });
        const label = (text, xPos, anchor) => {
            const t = svg("text", { x: xPos, y: H - 6, "text-anchor": anchor, class: "afk_pa_axis" });
            t.textContent = text;
            return t;
        };
        root.append(label(new Date(times[0]).toLocaleDateString(), PAD.left, "start"));
        root.append(label(new Date(t1).toLocaleDateString(), W - PAD.right, "end"));
        return root;
    }
}

registry.category("public.interactions").add("afkary_product_alerts.price_history", PriceHistory);
