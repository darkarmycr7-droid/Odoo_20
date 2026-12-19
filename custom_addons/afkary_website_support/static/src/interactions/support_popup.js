import { browser } from "@web/core/browser/browser";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

const SEEN_KEY = "afk_support_seen";
const GAP = 12; // px between the live chat button and ours
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/**
 * Floating support button and its popup. The popup only opens on a click; once
 * it has been opened, the button stops pulsing for the rest of the session.
 *
 * It is not registered for the website editor, where CSS hides the button.
 */
export class SupportPopup extends Interaction {
    static selector = ".afk_support";
    dynamicContent = {
        _root: {
            "t-att-class": () => ({
                afk_support_open: this.isOpen,
                afk_support_pulse: !this.isSeen,
            }),
            "t-att-style": () => ({
                "--afk-support-lift": `${this.lift}px`,
                "--afk-support-shift": `${this.shift}px`,
            }),
        },
        ".afk_support_fab": {
            "t-on-click": this.toggle,
            "t-att-aria-expanded": () => String(this.isOpen),
        },
        ".afk_support_close": { "t-on-click": () => this.close() },
        ".afk_support_status_open": { "t-att-class": () => ({ "d-none": !this.isAvailable }) },
        ".afk_support_status_closed": { "t-att-class": () => ({ "d-none": this.isAvailable }) },
        _document: {
            "t-on-click.capture": this.onDocumentClick,
            "t-on-keydown": this.onKeydown,
        },
        _window: { "t-on-resize": this.debounced(this.updateLift, 150) },
    };

    setup() {
        this.isOpen = false;
        this.isSeen = !!browser.sessionStorage.getItem(SEEN_KEY);
        this.isAvailable = this.computeAvailability();
        this.lift = 0;
        this.shift = 0;
        this.panelEl = this.el.querySelector(".afk_support_panel");
        this.fabEl = this.el.querySelector(".afk_support_fab");
        const whatsappEl = this.el.querySelector(".afk_support_whatsapp .afk_support_btn");
        if (whatsappEl && !isMobileOS()) {
            // wa.me opens the app on phones; computers go straight to WhatsApp Web.
            const url = new URL(whatsappEl.href);
            const phone = url.pathname.slice(1);
            const text = encodeURIComponent(url.searchParams.get("text"));
            whatsappEl.href = `https://web.whatsapp.com/send?phone=${phone}&text=${text}`;
        }
    }

    start() {
        this.watchLivechat();
    }

    // ------------------------------------------------------------ open / close

    toggle() {
        if (this.isOpen) {
            this.close();
        } else {
            this.open();
        }
    }

    open() {
        this.isOpen = true;
        this.isSeen = true;
        browser.sessionStorage.setItem(SEEN_KEY, "1");
        this.isAvailable = this.computeAvailability();
        this.updateContent();
        this.panelEl.focus({ preventScroll: true });
    }

    close({ restoreFocus = true } = {}) {
        this.isOpen = false;
        this.updateContent();
        if (restoreFocus) {
            this.fabEl.focus({ preventScroll: true });
        }
    }

    onDocumentClick(ev) {
        if (
            this.isOpen &&
            !this.panelEl.contains(ev.target) &&
            !this.fabEl.contains(ev.target)
        ) {
            this.close({ restoreFocus: false });
        }
    }

    onKeydown(ev) {
        if (this.isOpen && ev.key === "Escape") {
            this.close();
        }
    }

    // ----------------------------------------------------------- working hours

    /** Whether support is open now, in the timezone of the shop. */
    computeAvailability() {
        const hoursEl = this.el.querySelector(".afk_support_hours");
        if (!hoursEl) {
            return false;
        }
        const { from, to, days, tz } = hoursEl.dataset;
        const parts = Object.fromEntries(
            new Intl.DateTimeFormat("en-US", {
                timeZone: tz,
                weekday: "short",
                hour: "numeric",
                minute: "numeric",
                hourCycle: "h23",
            })
                .formatToParts(new Date())
                .map(({ type, value }) => [type, value])
        );
        const now = Number(parts.hour) + Number(parts.minute) / 60;
        const today = WEEKDAYS.indexOf(parts.weekday);
        const isWorkingDay = (day) => days.split(",").includes(String(day));
        const start = Number(from);
        const end = Number(to);
        if (start < end) {
            return isWorkingDay(today) && now >= start && now < end;
        }
        // Closing after midnight: the early hours belong to the day before.
        return (
            (isWorkingDay(today) && now >= start) || (isWorkingDay((today + 6) % 7) && now < end)
        );
    }

    // --------------------------------------------------------------- live chat

    /**
     * The live chat button uses the same corner. It lives in a shadow root added
     * after the page loads, and only shows when an operator is online, so follow
     * its real size and place (it can be dragged, and moves up at the end of the
     * page on phones) instead of reserving room for it.
     */
    async watchLivechat() {
        for (let attempt = 0; attempt < 30; attempt++) {
            const rootEl = document.querySelector(".o-livechat-root");
            this.bubblesEl = rootEl?.shadowRoot?.querySelector(".o-mail-ChatHub-bubbles");
            if (this.bubblesEl) {
                const sizeObserver = new ResizeObserver(() => this.updateLift());
                sizeObserver.observe(this.bubblesEl);
                const placeObserver = new MutationObserver(() => this.updateLift());
                placeObserver.observe(this.bubblesEl, { attributeFilter: ["class", "style"] });
                this.registerCleanup(() => {
                    sizeObserver.disconnect();
                    placeObserver.disconnect();
                });
                return;
            }
            await this.waitFor(new Promise((resolve) => browser.setTimeout(resolve, 500)));
        }
    }

    updateLift() {
        const bubbles = this.bubblesEl?.getBoundingClientRect();
        const fab = this.fabEl.getBoundingClientRect();
        const sameCorner =
            bubbles?.height && bubbles.left < fab.right && bubbles.right > fab.left;
        const lift = sameCorner ? window.innerHeight - bubbles.top + GAP : 0;
        // A tall stack of chats must not push the button off the screen.
        this.lift = Math.round(Math.min(lift, window.innerHeight / 2));
        // Line up the two circles; `fab` already includes the current shift.
        const center = (rect) => (rect.left + rect.right) / 2;
        this.shift = sameCorner ? Math.round(center(bubbles) - center(fab) + this.shift) : 0;
        this.updateContent();
    }
}

registry.category("public.interactions").add("afkary_website_support.popup", SupportPopup);
