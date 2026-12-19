import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

const DRAG_THRESHOLD = 6; // px before a press becomes a drag instead of a click
const VELOCITY_WINDOW = 100; // ms of mouse history used to measure the release speed
const MOMENTUM = 220; // ms of release speed turned into extra distance
const FOCUSABLE = "a[href], button:not([disabled])";

const clamp = (value, min, max) => Math.min(Math.max(value, min), max);

/**
 * Horizontal carousel for any row of cards: put the class `afk_carousel` on the
 * element that directly contains the cards. For Odoo's "Products" grid block, put
 * `afk_products_carousel` on the block: its cards arrive after the page loads.
 *
 * Touch and trackpad use the browser's own scrolling; this only adds mouse
 * dragging, the arrows and the arrow keys. Positions are distances from the
 * start of the row (left in English, right in Arabic), always >= 0.
 *
 * It is not registered for the website editor: there the row is plain content.
 */
export class AfkCarousel extends Interaction {
    static selector =
        ".afk_carousel, .afk_products_carousel .s_dynamic_snippet_grid_container";
    dynamicSelectors = {
        ...this.dynamicSelectors,
        _frame: () => this.el.parentElement,
        _prev: () => this.prevEl,
        _next: () => this.nextEl,
    };
    dynamicContent = {
        _root: {
            "t-att-class": () => ({ afk_carousel_scrollable: this.isScrollable }),
            "t-on-pointerdown": this.onPointerDown,
            "t-on-pointerenter.once": this.loadImages,
            "t-on-dragstart": this.onNativeDragStart,
            "t-on-click.capture": this.onClickCapture,
            "t-on-wheel": this.onWheel,
            "t-on-scroll": this.throttled(this.measure),
            "t-on-keydown": this.onKeydown,
        },
        _frame: { "t-att-class": () => ({ afk_carousel_frame: true }) },
        _prev: {
            "t-on-click": () => this.page(-1),
            "t-att-class": () => ({ afk_carousel_arrow_off: this.atStart }),
            "t-att-style": () => ({ top: `${this.arrowTop}px` }),
        },
        _next: {
            "t-on-click": () => this.page(1),
            "t-att-class": () => ({ afk_carousel_arrow_off: this.atEnd }),
            "t-att-style": () => ({ top: `${this.arrowTop}px` }),
        },
    };

    setup() {
        this.isRtl = getComputedStyle(this.el).direction === "rtl";
        this.isScrollable = false;
        this.atStart = true;
        this.atEnd = true;
        this.arrowTop = 0;
        this.drag = null;
        this.target = null; // where the running animation is heading
        this.ignoreClick = false;
        this.settleSoon = this.debounced(this.settle, 150);
    }

    start() {
        const sectionEl =
            this.el.closest(".afk_products_carousel") || this.el.closest("section");
        const title = sectionEl?.querySelector("h2, h3")?.textContent.trim();
        const label = (text) => (title ? `${text}: ${title}` : text);
        [this.prevEl, this.nextEl] = this.renderAt(
            "afkary_website_carousel.arrows",
            { prevLabel: label(_t("Previous")), nextLabel: label(_t("Next")) },
            this.el,
            "beforebegin"
        );
        const resizeObserver = new ResizeObserver(() => {
            this.measure();
            this.updateContent();
        });
        resizeObserver.observe(this.el);
        this.registerCleanup(() => {
            resizeObserver.disconnect();
            this.stopAnimation();
            this.endDrag?.();
            this.el.classList.remove("afk_carousel_moving", "afk_carousel_dragging");
        });
        this.measure();
        this.updateContent();
    }

    // ------------------------------------------------------------- geometry

    get position() {
        return Math.abs(this.el.scrollLeft);
    }

    set position(value) {
        this.el.scrollLeft = this.isRtl ? -value : value;
    }

    get maxPosition() {
        return this.el.scrollWidth - this.el.clientWidth;
    }

    measure() {
        const max = this.maxPosition;
        const position = this.position;
        this.isScrollable = max > 2; // ignore sub-pixel rounding
        this.atStart = !this.isScrollable || position <= 2;
        this.atEnd = !this.isScrollable || position >= max - 2;
        // Arrows are centred on the pictures, not on picture + text.
        // (Product pictures are cropped by their box: measure the box.)
        const mediaEl = this.el.querySelector(".oe_product_image, img") || this.el;
        this.arrowTop =
            this.el.offsetTop +
            (mediaEl === this.el ? 0 : parseFloat(getComputedStyle(this.el).paddingTop)) +
            mediaEl.offsetHeight / 2;
        // An arrow about to disappear hands its keyboard focus to the other one.
        const { activeElement } = document;
        if (this.isScrollable && this.atEnd && activeElement === this.nextEl) {
            this.prevEl.classList.remove("afk_carousel_arrow_off");
            this.prevEl.focus({ preventScroll: true });
        } else if (this.isScrollable && this.atStart && activeElement === this.prevEl) {
            this.nextEl.classList.remove("afk_carousel_arrow_off");
            this.nextEl.focus({ preventScroll: true });
        }
    }

    /** Start, width and resting position of every visible card. */
    getCards() {
        const box = this.el.getBoundingClientRect();
        const room = parseFloat(getComputedStyle(this.el).paddingInlineStart) || 0;
        const { position, maxPosition } = this;
        return [...this.el.children]
            .filter((el) => el.offsetWidth)
            .map((el) => {
                const rect = el.getBoundingClientRect();
                const offset = this.isRtl ? box.right - rect.right : rect.left - box.left;
                const start = position + offset - room;
                return { el, start, width: rect.width, stop: clamp(start, 0, maxPosition) };
            });
    }

    closestStop(position) {
        const stops = this.getCards().map((card) => card.stop);
        return stops.reduce(
            (best, stop) => (Math.abs(stop - position) < Math.abs(best - position) ? stop : best),
            stops[0] ?? 0
        );
    }

    // ------------------------------------------------------------- movement

    stopAnimation() {
        cancelAnimationFrame(this.frame);
        this.target = null;
    }

    /** Glide to a position, slowing down from the given speed (px/ms). */
    glideTo(target, speed = 0) {
        this.stopAnimation();
        const from = this.position;
        const distance = target - from;
        const finish = () => {
            this.position = target;
            this.target = null;
            // On a card edge now: giving snapping back moves nothing.
            this.el.classList.remove("afk_carousel_moving");
        };
        if (Math.abs(distance) < 1 || matchMedia("(prefers-reduced-motion: reduce)").matches) {
            finish();
            return;
        }
        this.target = target;
        this.el.classList.add("afk_carousel_moving");
        const natural = speed ? (3 * Math.abs(distance)) / Math.abs(speed) : 450;
        const duration = clamp(natural, 280, 700);
        let startTime;
        const step = (now) => {
            startTime ??= now;
            const progress = Math.min((now - startTime) / duration, 1);
            if (progress === 1) {
                finish();
                return;
            }
            this.position = from + distance * (1 - (1 - progress) ** 3);
            this.frame = requestAnimationFrame(step);
        };
        this.frame = requestAnimationFrame(step);
    }

    /** Come to rest on a card after the visitor interrupted an animation. */
    settle() {
        if (this.el.classList.contains("afk_carousel_moving") && !this.drag && this.target === null) {
            this.glideTo(this.closestStop(this.position));
        }
    }

    /** Move by (almost) one screen of cards, at least one card. */
    page(direction) {
        this.loadImages();
        const from = this.target ?? this.position;
        const stops = this.getCards().map((card) => card.stop);
        const wanted = from + direction * this.el.clientWidth * 0.8;
        const ahead = stops.filter((stop) => (stop - from) * direction > 2);
        if (!ahead.length) {
            return;
        }
        this.glideTo(
            ahead.reduce((best, stop) =>
                Math.abs(stop - wanted) < Math.abs(best - wanted) ? stop : best
            )
        );
    }

    /** Cards off to the side are lazy: fetch them before they slide in. */
    loadImages() {
        for (const imgEl of this.el.querySelectorAll("img[loading='lazy']")) {
            imgEl.loading = "eager";
        }
    }

    // ------------------------------------------------------------- mouse

    onPointerDown(ev) {
        this.ignoreClick = false;
        if (ev.pointerType !== "mouse") {
            // A finger takes over: let the browser scroll.
            this.stopAnimation();
            this.el.classList.remove("afk_carousel_moving");
            return;
        }
        if (ev.button !== 0 || !this.isScrollable) {
            return;
        }
        const wasMoving = this.target !== null;
        this.stopAnimation();
        this.endDrag?.();
        this.drag = {
            id: ev.pointerId,
            x: ev.clientX,
            position: this.position,
            active: false,
            samples: [],
        };
        const removers = [
            this.addListener(window, "pointermove", this.onPointerMove),
            this.addListener(window, "pointerup", this.onPointerUp),
            this.addListener(window, "pointercancel", this.onPointerUp),
        ];
        this.endDrag = () => {
            removers.forEach((remove) => remove());
            this.drag = null;
            this.endDrag = null;
        };
        if (wasMoving) {
            this.ignoreClick = true; // this press only stopped the row
        }
    }

    onPointerMove(ev) {
        const { drag } = this;
        if (!drag || ev.pointerId !== drag.id) {
            return;
        }
        if (!(ev.buttons & 1)) {
            this.onPointerUp(ev); // released where the page could not see it
            return;
        }
        const moved = ev.clientX - drag.x;
        if (!drag.active) {
            if (Math.abs(moved) < DRAG_THRESHOLD) {
                return;
            }
            drag.active = true;
            drag.x = ev.clientX; // no jump when the drag starts
            this.el.setPointerCapture(ev.pointerId);
            this.el.classList.add("afk_carousel_moving", "afk_carousel_dragging");
        }
        const towardsEnd = (ev.clientX - drag.x) * (this.isRtl ? 1 : -1);
        this.position = clamp(drag.position + towardsEnd, 0, this.maxPosition);
        drag.samples.push({ time: ev.timeStamp, position: this.position });
        while (ev.timeStamp - drag.samples[0].time > VELOCITY_WINDOW) {
            drag.samples.shift();
        }
    }

    onPointerUp(ev) {
        const { drag } = this;
        if (!drag || ev.pointerId !== drag.id) {
            return;
        }
        this.endDrag();
        this.el.classList.remove("afk_carousel_dragging");
        if (!drag.active) {
            this.settle();
            return;
        }
        // The browser sends a click right after this release: drop that one.
        this.ignoreClick = true;
        this.waitForTimeout(() => (this.ignoreClick = false), 50);
        const recent = drag.samples.filter(({ time }) => ev.timeStamp - time <= VELOCITY_WINDOW);
        const first = recent[0];
        const last = recent.at(-1);
        const speed =
            recent.length > 1 && last.time > first.time
                ? (last.position - first.position) / (last.time - first.time)
                : 0;
        this.glideTo(this.closestStop(this.position + speed * MOMENTUM), speed);
    }

    onNativeDragStart(ev) {
        if (this.isScrollable) {
            ev.preventDefault(); // no ghost image of the picture or link
        }
    }

    onClickCapture(ev) {
        if (this.ignoreClick) {
            ev.preventDefault();
            ev.stopPropagation();
            this.ignoreClick = false;
        }
    }

    onWheel(ev) {
        const isHorizontal = ev.shiftKey || Math.abs(ev.deltaX) > Math.abs(ev.deltaY);
        if (isHorizontal && this.el.classList.contains("afk_carousel_moving") && !this.drag) {
            this.stopAnimation();
            this.settleSoon();
        }
    }

    // ------------------------------------------------------------- keyboard

    onKeydown(ev) {
        if (
            !["ArrowLeft", "ArrowRight"].includes(ev.key) ||
            ev.altKey || ev.ctrlKey || ev.metaKey || ev.shiftKey ||
            !this.isScrollable ||
            ev.target.closest("input, textarea, select, [contenteditable='true']")
        ) {
            return;
        }
        const cards = this.getCards();
        const current = cards.findIndex((card) => card.el.contains(ev.target));
        const step = (ev.key === "ArrowRight") === this.isRtl ? -1 : 1;
        const card = cards[current + step];
        const focusEl = card?.el.matches(FOCUSABLE) ? card.el : card?.el.querySelector(FOCUSABLE);
        if (current < 0 || !focusEl) {
            return;
        }
        ev.preventDefault();
        this.loadImages();
        focusEl.focus({ preventScroll: true });
        // Move only if the card is not completely in view.
        const from = this.target ?? this.position;
        const room = parseFloat(getComputedStyle(this.el).paddingInlineStart) || 0;
        const viewWidth = this.el.clientWidth - 2 * room;
        const cardEnd = card.start + card.width;
        if (card.start < from - 1) {
            this.glideTo(card.stop);
        } else if (cardEnd > from + viewWidth + 1) {
            const stops = cards.map(({ stop }) => stop);
            this.glideTo(stops.find((stop) => stop >= cardEnd - viewWidth - 1) ?? this.maxPosition);
        }
    }
}

registry.category("public.interactions").add("afkary_website_carousel.carousel", AfkCarousel);
