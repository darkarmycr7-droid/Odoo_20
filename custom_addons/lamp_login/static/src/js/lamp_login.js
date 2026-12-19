/**
 * Lamp Login: the visual layer of the login page.
 *
 * Security model: this script never decides whether a user is authenticated.
 * Pulling the cord (or pressing Enter / the "Log in" button) submits the
 * stock Odoo login form, with its CSRF token and every field, to the stock
 * /web/login controller. The lamp only fully switches on once that controller
 * has answered with a redirect away from the login page, i.e. after Odoo
 * accepted the credentials and opened the session. Any other answer is shown
 * as a failure, or handed back to Odoo with a normal form submission.
 */

const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const BASE_LIGHT = 0.07;
const LOGIN_PATH = "/web/login";

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const easeOutCubic = (t) => 1 - Math.pow(1 - t, 3);
const easeInOutCubic = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

class LampLogin {
    constructor(scene, form) {
        this.scene = scene;
        this.form = form;
        this.fixture = scene.querySelector(".o_lamp_fixture");
        this.cord = scene.querySelector(".o_lamp_cord");
        this.chain = scene.querySelector(".o_lamp_chain");
        this.handle = scene.querySelector(".o_lamp_handle");
        this.card = scene.querySelector(".o_lamp_card");
        this.status = scene.querySelector(".o_lamp_status");
        this.hintSub = scene.querySelector(".o_lamp_hint_sub");
        this.canvas = scene.querySelector(".o_lamp_dust");

        this.state = "idle"; // idle | auth | success
        this.light = BASE_LIGHT;
        this.lightAnim = null;
        this.breathing = false;

        // Cord physics: y = pull distance (px), ang = cord swing (deg)
        this.y = 0;
        this.vy = 0;
        this.ang = 0;
        this.va = 0;
        this.headAng = 0;
        this.headVa = 0;
        this.dragging = false;
        this.autoPull = null;
        this.armedHaptic = false;
        this.bypassIntercept = false;

        // Remember fields that are read-only by design (e.g. the database name).
        for (const input of form.querySelectorAll("input[readonly]")) {
            input.setAttribute("data-lamp-readonly", "1");
        }

        this.readGeometry();
        this.setupDust();
        this.bindEvents();
        this.updateArmed();

        this.lastT = performance.now();
        requestAnimationFrame((t) => this.frame(t));

        // A server-rendered error (e.g. after a plain form submission) gets the failed-lamp treatment.
        if (this.form.querySelector(".alert-danger")) {
            this.scene.dataset.lampState = "idle";
            this.animateLight(this.failKeys());
        }
    }

    // ------------------------------------------------------------ geometry

    cssPx(name) {
        return parseFloat(getComputedStyle(this.scene).getPropertyValue(name)) || 0;
    }

    readGeometry() {
        const prev = this.fixture.style.transform;
        this.fixture.style.transform = "none";
        const sceneRect = this.scene.getBoundingClientRect();
        const rim = this.scene.querySelector(".o_lamp_rim").getBoundingClientRect();
        const canopy = this.scene.querySelector(".o_lamp_canopy").getBoundingClientRect();
        this.fixture.style.transform = prev;

        this.rimY = rim.top + rim.height / 2 - sceneRect.top;
        this.rimX = rim.left + rim.width / 2 - sceneRect.left;
        this.pivotY = canopy.top - sceneRect.top;
        this.scene.style.setProperty("--rim-y", `${this.rimY}px`);
        this.scene.style.setProperty("--pivot-y", `${this.pivotY}px`);

        this.rest = this.cssPx("--cord-rest");
        this.travel = this.cssPx("--cord-travel");
        this.threshold = this.travel * 0.72;
        this.rimHalf = this.cssPx("--rim-half");
        this.spread = parseFloat(getComputedStyle(this.scene).getPropertyValue("--spread")) || 0.5;
        this.sceneW = sceneRect.width;
        this.sceneH = sceneRect.height;
        this.resizeDust();
    }

    // ------------------------------------------------------------ events

    bindEvents() {
        // Capture phase: runs before Odoo's own login interaction, so a
        // keyboard / button submission plays the same cord pull first.
        document.addEventListener(
            "submit",
            (ev) => {
                if (ev.target !== this.form || this.bypassIntercept) {
                    return;
                }
                ev.preventDefault();
                if (this.state === "idle") {
                    this.startAutoPull(ev.submitter || null);
                }
            },
            true
        );

        this.form.addEventListener("input", () => this.updateArmed());
        this.form.addEventListener("change", () => this.updateArmed());

        const h = this.handle;
        h.addEventListener("pointerdown", (ev) => this.onPointerDown(ev));
        h.addEventListener("pointermove", (ev) => this.onPointerMove(ev));
        h.addEventListener("pointerup", (ev) => this.onPointerUp(ev));
        h.addEventListener("pointercancel", (ev) => this.onPointerUp(ev, true));
        h.addEventListener("lostpointercapture", (ev) => this.dragging && this.onPointerUp(ev, true));
        h.addEventListener("click", (ev) => {
            // detail === 0: activated from the keyboard (Enter / Space).
            if (ev.detail === 0 && this.state === "idle") {
                this.startAutoPull(null);
            }
        });
        h.addEventListener("keydown", (ev) => {
            if (ev.key === "ArrowDown" && this.state === "idle") {
                ev.preventDefault();
                this.startAutoPull(null);
            }
        });

        let resizeTimer;
        window.addEventListener("resize", () => {
            clearTimeout(resizeTimer);
            resizeTimer = setTimeout(() => this.readGeometry(), 120);
        });
        // Coming back with the browser's back button from the backend.
        window.addEventListener("pageshow", (ev) => {
            if (ev.persisted) {
                this.reset();
            }
        });
    }

    onPointerDown(ev) {
        if (this.state !== "idle" || this.autoPull || (ev.button !== undefined && ev.button > 0)) {
            return;
        }
        ev.preventDefault();
        this.handle.setPointerCapture(ev.pointerId);
        this.dragging = true;
        this.armedHaptic = false;
        this.dragStartY = ev.clientY - this.y;
        this.dragStartX = ev.clientX;
        this.scene.classList.add("is-dragging");
        this.ensureAudio();
    }

    onPointerMove(ev) {
        if (!this.dragging) {
            return;
        }
        const raw = ev.clientY - this.dragStartY;
        // Linear up to full travel, then rubber-band resistance.
        let y = raw <= this.travel ? Math.max(0, raw) : this.travel + (raw - this.travel) * 0.22;
        y = Math.min(y, this.travel * 1.3);
        this.vy = (y - this.y) * 60;
        this.y = y;
        const dx = ev.clientX - this.dragStartX;
        this.ang = clamp((-Math.atan2(dx, this.rest + this.y) * 180) / Math.PI, -24, 24);
        this.va = 0;

        const ready = this.y >= this.threshold;
        this.scene.classList.toggle("is-ready", ready);
        if (ready && !this.armedHaptic) {
            this.armedHaptic = true;
            navigator.vibrate?.(12);
            this.playClick(0.35);
        } else if (!ready) {
            this.armedHaptic = false;
        }
    }

    onPointerUp(ev, cancelled = false) {
        if (!this.dragging) {
            return;
        }
        this.dragging = false;
        this.scene.classList.remove("is-dragging", "is-ready");
        const pulled = !cancelled && this.y >= this.threshold;
        this.vy = 0;
        if (pulled) {
            this.playClick(1);
            this.attempt(null);
        } else if (this.y < 6) {
            // A simple tap: give the cord a little tug so it feels alive.
            this.vy = 260;
        }
    }

    startAutoPull(submitter) {
        if (this.autoPull) {
            return;
        }
        this.ensureAudio();
        this.autoPull = {
            start: performance.now(),
            dur: REDUCED_MOTION ? 1 : 300,
            from: this.y,
            submitter,
        };
    }

    // ------------------------------------------------------------ physics loop

    frame(t) {
        const dt = Math.min(0.033, (t - this.lastT) / 1000);
        this.lastT = t;

        if (this.autoPull) {
            const p = clamp((t - this.autoPull.start) / this.autoPull.dur, 0, 1);
            this.y = this.autoPull.from + (this.travel * 0.92 - this.autoPull.from) * easeInOutCubic(p);
            this.ang *= 0.9;
            if (p >= 1) {
                const { submitter } = this.autoPull;
                this.autoPull = null;
                this.vy = 0;
                this.playClick(1);
                this.attempt(submitter);
            }
        } else if (!this.dragging) {
            if (REDUCED_MOTION) {
                this.y += (0 - this.y) * Math.min(1, dt * 14);
                this.ang += (0 - this.ang) * Math.min(1, dt * 14);
            } else {
                // Under-damped springs: the cord snaps back and bounces.
                const ay = -340 * this.y - 13 * this.vy;
                this.vy += ay * dt;
                this.y += this.vy * dt;
                const aa = -38 * this.ang - 1.9 * this.va;
                this.va += aa * dt;
                this.ang += this.va * dt;
                if (Math.abs(this.y) < 0.05 && Math.abs(this.vy) < 0.5) {
                    this.y = 0;
                    this.vy = 0;
                }
            }
            this.y = Math.max(-18, this.y);
        }

        // The lamp follows the cord a little: tilt from sideways pulls, a
        // gentle pendulum, and it dips when the cord is yanked.
        if (!REDUCED_MOTION) {
            const target = this.ang * 0.14;
            const ha = -26 * (this.headAng - target) - 2.2 * this.headVa;
            this.headVa += ha * dt;
            this.headAng += this.headVa * dt;
        } else {
            this.headAng = 0;
        }

        this.updateLight(t, dt);
        this.render();
        this.drawDust(t, dt);
        requestAnimationFrame((nt) => this.frame(nt));
    }

    render() {
        const y = Math.max(0, this.y);
        const bob = Math.max(0, this.y) * 0.05;
        this.fixture.style.transform = `translateY(${bob.toFixed(2)}px) rotate(${this.headAng.toFixed(3)}deg)`;
        this.scene.style.setProperty("--head-ang", `${this.headAng.toFixed(3)}deg`);
        this.cord.style.transform = `rotate(${this.ang.toFixed(3)}deg)`;
        const len = this.rest + this.y;
        this.chain.style.height = `${Math.max(8, len).toFixed(1)}px`;
        this.handle.style.transform = `translateY(${Math.max(8, len).toFixed(1)}px)`;
        this.scene.style.setProperty("--lamp", this.displayLight(y).toFixed(4));
    }

    // ------------------------------------------------------------ light

    displayLight(y) {
        // Cord tension makes the filament glow a touch before the switch clicks.
        const tension = this.state === "idle" ? (y / Math.max(1, this.travel)) * 0.06 : 0;
        return clamp(this.light + tension, 0, 1);
    }

    /**
     * Animate this.light through keyframes [[ms, value], ...] starting from the current value.
     */
    animateLight(keys) {
        if (this.lightAnim) {
            this.lightAnim.resolve();
        }
        return new Promise((resolve) => {
            const timeline = [[0, this.light], ...keys];
            this.lightAnim = { start: performance.now(), timeline, resolve };
        });
    }

    updateLight(t) {
        if (this.lightAnim) {
            const { start, timeline, resolve } = this.lightAnim;
            const el = t - start;
            const last = timeline[timeline.length - 1];
            if (el >= last[0]) {
                this.light = last[1];
                this.lightAnim = null;
                resolve();
            } else {
                let i = 1;
                while (timeline[i][0] < el) {
                    i++;
                }
                const [t0, v0] = timeline[i - 1];
                const [t1, v1] = timeline[i];
                const p = t1 === t0 ? 1 : (el - t0) / (t1 - t0);
                this.light = v0 + (v1 - v0) * easeOutCubic(p);
            }
        } else if (this.breathing) {
            // Waiting for the server: the filament warms and hums.
            this.light = 0.46 + Math.sin(t / 260) * 0.05 + Math.sin(t / 97) * 0.015;
        }
    }

    failKeys() {
        if (REDUCED_MOTION) {
            return [[250, BASE_LIGHT]];
        }
        return [
            [60, 0.85], [110, 0.12], [170, 0.62], [205, 0.05],
            [290, 0.38], [330, 0.03], [420, 0.18], [760, BASE_LIGHT],
        ];
    }

    // ------------------------------------------------------------ authentication

    usesExternalCaptcha() {
        // reCAPTCHA / Turnstile hook into the native submit event; let them.
        return Boolean(
            window.grecaptcha ||
            window.turnstile ||
            this.form.querySelector("[name='recaptcha_token_response'], [name='turnstile_captcha'], .s_turnstile")
        );
    }

    async attempt(submitter) {
        if (this.state !== "idle") {
            return;
        }
        if (this.form.classList.contains("d-none")) {
            this.announce("Choose an account first.");
            await this.animateLight([[90, 0.22], [260, BASE_LIGHT]]);
            return;
        }
        if (!this.form.checkValidity()) {
            this.announce("Enter your email and password first.");
            this.form.reportValidity();
            this.shake();
            await this.animateLight(REDUCED_MOTION ? [[1, BASE_LIGHT]] : [[60, 0.3], [130, BASE_LIGHT], [190, 0.2], [340, BASE_LIGHT]]);
            return;
        }

        // Snapshot the form exactly as a native submission would send it
        // (csrf_token, login, password, type, redirect, db, the submitter button...).
        let body;
        try {
            body = new FormData(this.form, submitter || undefined);
        } catch {
            body = new FormData(this.form);
            if (submitter?.name) {
                body.append(submitter.name, submitter.value);
            }
        }

        this.setState("auth");
        this.setBusy(true);
        this.announce("Checking your credentials…");
        this.animateLight(REDUCED_MOTION ? [[200, 0.45]] : [[50, 0.55], [100, 0.14], [170, 0.62], [230, 0.28], [420, 0.48]]).then(() => {
            if (this.state === "auth") {
                this.breathing = true;
            }
        });

        if (this.usesExternalCaptcha()) {
            await wait(REDUCED_MOTION ? 0 : 450);
            this.nativeSubmit(submitter);
            return;
        }

        const url = new URL(this.form.getAttribute("action") || LOGIN_PATH, window.location.href);
        url.hash = "";
        let response;
        try {
            const [res] = await Promise.all([
                fetch(url.href, { method: "POST", body, credentials: "same-origin", redirect: "follow" }),
                wait(REDUCED_MOTION ? 0 : 650), // let the filament warm up, even on a fast server
            ]);
            response = res;
        } catch {
            // Network trouble: hand the form back to the browser and Odoo.
            this.nativeSubmit(submitter);
            return;
        }

        const finalUrl = new URL(response.url || url.href);
        if (response.redirected && finalUrl.origin === window.location.origin && finalUrl.pathname !== LOGIN_PATH) {
            // Odoo authenticated the user and redirected away from the login page.
            this.succeed(finalUrl);
            return;
        }
        if (!response.ok) {
            // Session expired, CSRF failure, server error: let Odoo render it.
            this.nativeSubmit(submitter);
            return;
        }
        const html = await response.text();
        const doc = new DOMParser().parseFromString(html, "text/html");
        const errorEl = doc.querySelector(".oe_login_form .alert-danger, .oe_login_form [role='alert']");
        const freshToken = doc.querySelector(".oe_login_form input[name='csrf_token']")?.value;
        if (freshToken) {
            this.form.querySelector("input[name='csrf_token']").value = freshToken;
        }
        if (!errorEl) {
            // Unexpected page: don't guess, let the regular form flow take over.
            this.nativeSubmit(submitter);
            return;
        }
        this.fail(errorEl.textContent.trim());
    }

    nativeSubmit(submitter) {
        this.setBusy(false);
        this.bypassIntercept = true;
        // Same as the template's own onsubmit: keep the URL hash for the redirect.
        this.form.action = LOGIN_PATH + window.location.hash;
        if (this.form.requestSubmit) {
            this.form.requestSubmit(submitter && submitter.form === this.form ? submitter : undefined);
        } else {
            this.form.submit();
        }
    }

    async succeed(url) {
        this.setState("success");
        this.breathing = false;
        this.announce("Welcome. Opening…");
        if (!url.hash && window.location.hash) {
            url.hash = window.location.hash;
        }
        await this.animateLight(REDUCED_MOTION ? [[150, 1]] : [[70, 1], [120, 0.7], [320, 1]]);
        this.scene.classList.add("is-lit");
        await wait(REDUCED_MOTION ? 0 : 420);
        this.scene.classList.add("is-burst");
        await wait(REDUCED_MOTION ? 400 : 1150);
        window.location.assign(url.href);
    }

    async fail(message) {
        this.breathing = false;
        this.setBusy(false);
        this.showError(message);
        this.announce(message);
        const pwd = this.form.querySelector("input[name='password']");
        if (pwd) {
            pwd.value = "";
            pwd.focus();
        }
        this.updateArmed();
        this.shake();
        this.vy = -120; // the cord jolts as the lamp dies
        await this.animateLight(this.failKeys());
        this.setState("idle");
    }

    reset() {
        this.scene.classList.remove("is-lit", "is-burst");
        this.breathing = false;
        this.bypassIntercept = false;
        this.setBusy(false);
        this.setState("idle");
        this.light = BASE_LIGHT;
        this.lightAnim = null;
    }

    // ------------------------------------------------------------ UI helpers

    setState(state) {
        this.state = state;
        this.scene.dataset.lampState = state;
    }

    setBusy(busy) {
        this.form.setAttribute("aria-busy", busy ? "true" : "false");
        for (const input of this.form.querySelectorAll("input:not([type='hidden'])")) {
            input.readOnly = busy || input.hasAttribute("data-lamp-readonly");
        }
        for (const btn of this.form.querySelectorAll("button")) {
            btn.disabled = busy;
        }
        this.handle.setAttribute("aria-disabled", busy ? "true" : "false");
    }

    showError(message) {
        let alert = this.form.querySelector(".alert-danger");
        if (!alert) {
            alert = document.createElement("p");
            alert.className = "alert alert-danger";
            alert.setAttribute("role", "alert");
            const buttons = this.form.querySelector(".oe_login_buttons");
            this.form.insertBefore(alert, buttons);
        }
        alert.textContent = message;
    }

    announce(text) {
        if (this.status) {
            this.status.textContent = "";
            // re-set on next tick so screen readers repeat identical messages
            setTimeout(() => (this.status.textContent = text), 30);
        }
    }

    shake() {
        if (REDUCED_MOTION) {
            return;
        }
        this.card.classList.remove("is-shaking");
        void this.card.offsetWidth;
        this.card.classList.add("is-shaking");
    }

    updateArmed() {
        const login = this.form.querySelector("input[name='login']");
        const pwd = this.form.querySelector("input[name='password']");
        const armed = Boolean(login?.value.trim() && pwd?.value);
        this.scene.classList.toggle("is-armed", armed);
    }

    // ------------------------------------------------------------ sound

    ensureAudio() {
        if (this.audio !== undefined) {
            return;
        }
        try {
            const Ctx = window.AudioContext || window.webkitAudioContext;
            this.audio = Ctx ? new Ctx() : null;
        } catch {
            this.audio = null;
        }
    }

    /** A short, soft mechanical "tick" of a pull switch, synthesised (no asset). */
    playClick(strength) {
        const ctx = this.audio;
        if (!ctx) {
            return;
        }
        try {
            if (ctx.state === "suspended") {
                ctx.resume();
            }
            const now = ctx.currentTime;
            const len = Math.floor(ctx.sampleRate * 0.03);
            const buffer = ctx.createBuffer(1, len, ctx.sampleRate);
            const data = buffer.getChannelData(0);
            for (let i = 0; i < len; i++) {
                data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 6);
            }
            const src = ctx.createBufferSource();
            src.buffer = buffer;
            const filter = ctx.createBiquadFilter();
            filter.type = "bandpass";
            filter.frequency.value = 2200;
            filter.Q.value = 1.4;
            const gain = ctx.createGain();
            gain.gain.value = 0.22 * strength;
            src.connect(filter).connect(gain).connect(ctx.destination);
            src.start(now);

            const osc = ctx.createOscillator();
            const og = ctx.createGain();
            osc.frequency.setValueAtTime(150, now);
            osc.frequency.exponentialRampToValueAtTime(60, now + 0.08);
            og.gain.setValueAtTime(0.12 * strength, now);
            og.gain.exponentialRampToValueAtTime(0.0001, now + 0.1);
            osc.connect(og).connect(ctx.destination);
            osc.start(now);
            osc.stop(now + 0.11);
        } catch {
            // Sound is decoration only.
        }
    }

    // ------------------------------------------------------------ dust in the beam

    setupDust() {
        this.ctx2d = !REDUCED_MOTION && this.canvas ? this.canvas.getContext("2d") : null;
        const count = window.innerWidth < 576 ? 38 : 70;
        this.motes = Array.from({ length: count }, () => this.newMote(true));
    }

    resizeDust() {
        if (!this.canvas) {
            return;
        }
        this.dpr = Math.min(2, window.devicePixelRatio || 1);
        this.canvas.width = Math.round(this.sceneW * this.dpr);
        this.canvas.height = Math.round(this.sceneH * this.dpr);
    }

    newMote(anywhere) {
        const h = Math.max(200, (this.sceneH || 800) - (this.rimY || 200));
        return {
            d: anywhere ? Math.random() * h : h * (0.2 + Math.random() * 0.8), // depth below rim
            u: Math.random() * 2 - 1, // position across the cone, -1..1
            r: 0.4 + Math.random() * 1.5,
            vd: (Math.random() - 0.6) * 9,
            vu: (Math.random() - 0.5) * 0.03,
            tw: Math.random() * Math.PI * 2,
        };
    }

    drawDust(t, dt) {
        const ctx = this.ctx2d;
        if (!ctx) {
            return;
        }
        const light = this.displayLight(0);
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
        if (light < 0.12) {
            return;
        }
        ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
        const h = Math.max(200, this.sceneH - this.rimY);
        const tilt = (this.headAng * Math.PI) / 180;
        for (const m of this.motes) {
            m.d += m.vd * dt;
            m.u += m.vu * dt + Math.sin(t / 1800 + m.tw) * 0.0008;
            if (m.d < 0 || m.d > h || Math.abs(m.u) > 1) {
                Object.assign(m, this.newMote(false));
                continue;
            }
            const half = this.rimHalf + m.d * this.spread;
            const x = this.rimX + m.u * half + Math.sin(tilt) * m.d;
            const y = this.rimY + m.d;
            const edge = 1 - Math.pow(Math.abs(m.u), 3);
            const fade = Math.pow(1 - m.d / h, 1.4);
            const twinkle = 0.55 + 0.45 * Math.sin(t / 420 + m.tw);
            const a = light * edge * fade * twinkle * 0.75;
            if (a < 0.01) {
                continue;
            }
            ctx.beginPath();
            ctx.fillStyle = `rgba(255, 228, 176, ${a.toFixed(3)})`;
            ctx.arc(x, y, m.r, 0, Math.PI * 2);
            ctx.fill();
        }
    }
}

function start() {
    const scene = document.querySelector(".o_lamp_scene");
    const form = scene?.querySelector("form.oe_login_form");
    if (scene && form && !scene.dataset.lampReady) {
        scene.dataset.lampReady = "1";
        new LampLogin(scene, form);
    }
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
} else {
    start();
}
