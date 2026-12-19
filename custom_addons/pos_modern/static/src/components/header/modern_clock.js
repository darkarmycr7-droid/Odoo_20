import { Component, onMounted, onWillUnmount, signal } from "@odoo/owl";

const { DateTime } = luxon;

/** Date and time in the header; re-renders only itself, every 15 seconds. */
export class ModernClock extends Component {
    static template = "pos_modern.Clock";

    now = signal(DateTime.now());

    setup() {
        let timer;
        onMounted(() => {
            timer = setInterval(() => this.now.set(DateTime.now()), 15000);
        });
        onWillUnmount(() => clearInterval(timer));
    }

    get time() {
        return this.now().toLocaleString(DateTime.TIME_SIMPLE);
    }

    get date() {
        return this.now().toLocaleString({ weekday: "short", day: "numeric", month: "short", year: "numeric" });
    }
}
