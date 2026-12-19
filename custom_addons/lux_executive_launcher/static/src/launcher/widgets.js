import { Component, onMounted, onWillUnmount, proxy, signal, t, useProps } from "@odoo/owl";
import { localization } from "@web/core/l10n/localization";

const { DateTime } = luxon;

/**
 * Live clock. Lives in its own component so that only this tiny subtree
 * re-renders every second, never the whole launcher.
 */
export class LuxClock extends Component {
    static template = "lux_executive_launcher.Clock";
    props = useProps({
        mode: t.string().optional(), // "digital" | "compact"
    });

    setup() {
        this.state = proxy({ now: DateTime.local() });
        let timer;
        onMounted(() => {
            // align ticks on the second boundary
            const tick = () => {
                this.state.now = DateTime.local();
                timer = window.setTimeout(tick, 1000 - (Date.now() % 1000) + 5);
            };
            timer = window.setTimeout(tick, 1000 - (Date.now() % 1000) + 5);
        });
        onWillUnmount(() => window.clearTimeout(timer));
    }

    get is24h() {
        return !/a/.test(localization.timeFormat || "");
    }

    get hours() {
        return this.state.now.toFormat(this.is24h ? "HH" : "hh");
    }
    get minutes() {
        return this.state.now.toFormat("mm");
    }
    get seconds() {
        return this.state.now.toFormat("ss");
    }
    get meridiem() {
        return this.is24h ? "" : this.state.now.toFormat("a");
    }
    get compactDate() {
        return this.state.now.toLocaleString({ weekday: "short", day: "numeric", month: "short" });
    }
    get compactTime() {
        return this.state.now.toLocaleString(DateTime.TIME_SIMPLE);
    }
}

/**
 * Floating golden dust drawn on a single canvas. Lightweight by design:
 * ~1 particle per 26k px² (capped), paused when the tab is hidden, static
 * when the user prefers reduced motion.
 */
export class LuxParticles extends Component {
    static template = "lux_executive_launcher.Particles";

    canvasRef = signal.ref();

    setup() {
        let frame = null;
        let particles = [];
        let ctx = null;
        let width = 0;
        let height = 0;
        const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

        const resize = () => {
            const canvas = this.canvasRef();
            if (!canvas) {
                return;
            }
            const dpr = Math.min(window.devicePixelRatio || 1, 2);
            const rect = canvas.getBoundingClientRect();
            width = rect.width;
            height = rect.height;
            canvas.width = Math.round(width * dpr);
            canvas.height = Math.round(height * dpr);
            ctx = canvas.getContext("2d");
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
            const count = Math.min(70, Math.max(18, Math.round((width * height) / 26000)));
            particles = Array.from({ length: count }, () => spawn(true));
            if (reduced) {
                draw(0);
            }
        };

        const spawn = (anywhere) => ({
            x: Math.random() * width,
            y: anywhere ? Math.random() * height : height + 10,
            r: 0.5 + Math.random() * 1.7,
            vy: 0.08 + Math.random() * 0.28,
            sway: 0.3 + Math.random() * 0.9,
            phase: Math.random() * Math.PI * 2,
            alpha: 0.15 + Math.random() * 0.55,
            twinkle: 0.6 + Math.random() * 1.6,
        });

        const draw = (time) => {
            if (!ctx) {
                return;
            }
            ctx.clearRect(0, 0, width, height);
            for (const p of particles) {
                if (!reduced) {
                    p.y -= p.vy;
                    p.x += Math.sin(time / 2600 * p.sway + p.phase) * 0.18;
                    if (p.y < -10) {
                        Object.assign(p, spawn(false));
                    }
                }
                const a = p.alpha * (0.55 + 0.45 * Math.sin(time / 1000 * p.twinkle + p.phase));
                const g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r * 4);
                g.addColorStop(0, `rgba(255, 226, 160, ${a})`);
                g.addColorStop(0.35, `rgba(217, 179, 108, ${a * 0.45})`);
                g.addColorStop(1, "rgba(217, 179, 108, 0)");
                ctx.fillStyle = g;
                ctx.beginPath();
                ctx.arc(p.x, p.y, p.r * 4, 0, Math.PI * 2);
                ctx.fill();
            }
        };

        const loop = (time) => {
            draw(time);
            frame = window.requestAnimationFrame(loop);
        };
        const start = () => {
            if (!reduced && frame === null && !document.hidden) {
                frame = window.requestAnimationFrame(loop);
            }
        };
        const stop = () => {
            if (frame !== null) {
                window.cancelAnimationFrame(frame);
                frame = null;
            }
        };
        const onVisibility = () => (document.hidden ? stop() : start());
        let resizeTimer;
        const onResize = () => {
            window.clearTimeout(resizeTimer);
            resizeTimer = window.setTimeout(resize, 150);
        };

        onMounted(() => {
            resize();
            start();
            window.addEventListener("resize", onResize);
            document.addEventListener("visibilitychange", onVisibility);
        });
        onWillUnmount(() => {
            stop();
            window.clearTimeout(resizeTimer);
            window.removeEventListener("resize", onResize);
            document.removeEventListener("visibilitychange", onVisibility);
        });
    }
}
