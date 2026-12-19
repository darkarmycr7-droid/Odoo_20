import { Component, onMounted, onWillStart, onWillUnmount, proxy, signal, useScope } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { deserializeDate, deserializeDateTime, formatDate } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { ErrorHandler } from "@web/core/utils/components";
import { useBus, useService } from "@web/core/utils/hooks";
import { fuzzyLookup } from "@web/core/utils/search";
import { imageUrl } from "@web/core/utils/urls";
import { computeAppsAndMenuItems, reorderApps } from "@web/webclient/menus/menu_helpers";

import { LuxIcon } from "./icons";
import { LuxClock, LuxParticles } from "./widgets";

const { DateTime } = luxon;

const systrayRegistry = registry.category("systray");
const SIDEBAR_KEY = "lux_launcher.sidebar_collapsed";
const ACTIVE_BODY_CLASS = "o_lux_launcher_active";

export const DEPARTMENTS = [
    { key: "business", icon: "sales", label: _t("Business Management"), tagline: _t("Sell, deliver and grow") },
    { key: "finance", icon: "accounting", label: _t("Finance & Accounting"), tagline: _t("Cash, ledgers and control") },
    { key: "operations", icon: "inventory", label: _t("Operations"), tagline: _t("Supply, stock and production") },
    { key: "hr", icon: "employees", label: _t("Human Resources"), tagline: _t("People and organisation") },
    { key: "customer", icon: "crm", label: _t("Customer Relations"), tagline: _t("Clients, partners and conversations") },
    { key: "admin", icon: "settings", label: _t("Administration"), tagline: _t("Configuration and control") },
];

/**
 * Executive App Launcher (client action).
 *
 * Applications come from the menu service (already filtered server-side by the
 * user's groups), and are opened with `menu.selectMenu`, exactly like the
 * standard home menu. The launcher never decides by itself which app exists.
 */
export class ExecutiveLauncher extends Component {
    static template = "lux_executive_launcher.Launcher";
    static target = "fullscreen";
    static components = { LuxIcon, LuxClock, LuxParticles, ErrorHandler };

    searchRef = signal.ref();
    scrollRef = signal.ref();
    scope = useScope();

    setup() {
        this.menuService = useService("menu");
        this.actionService = useService("action");
        this.orm = useService("orm");
        this.commandService = useService("command");
        this.ui = useService("ui");
        this.tracker = useService("lux_launcher_tracker");

        this.departments = DEPARTMENTS;
        this.user = user;
        this.avatarUrl = imageUrl("res.partner", user.partnerId, "avatar_128", { unique: user.writeDate });
        const company = user.activeCompany || {};
        this.company = company;
        this.companyLogoUrl = company.id ? `/web/binary/company_logo?company=${company.id}` : "/web/binary/company_logo";

        this.state = proxy({
            ready: false,
            loadingPanel: false,
            data: this._emptyData(),
            apps: [],
            menuItems: [],
            search: "",
            department: "all",
            quickTab: "favorites",
            sidebarCollapsed: window.localStorage.getItem(SIDEBAR_KEY) === "1",
            sidebarOpen: false,
            openingId: null,
            activeNav: "home",
            logoFailed: false,
            searchFocused: false,
        });
        this._loadMenus();

        useBus(this.env.bus, "MENUS:APP-CHANGED", () => this._loadMenus());

        onWillStart(async () => {
            await this._loadData();
            this.state.ready = true;
        });

        const onKeydown = (ev) => this._onGlobalKeydown(ev);
        onMounted(() => {
            document.body.classList.add(ACTIVE_BODY_CLASS);
            window.addEventListener("keydown", onKeydown);
        });
        onWillUnmount(() => {
            document.body.classList.remove(ACTIVE_BODY_CLASS);
            window.removeEventListener("keydown", onKeydown);
        });
    }

    // ------------------------------------------------------------------
    // Data
    // ------------------------------------------------------------------

    _emptyData() {
        return {
            profile: { name: user.name },
            apps: {},
            preferences: { favorites: [], recent: [], frequent: [] },
            activities: [],
            activity_counts: {},
            pending: [],
            tasks: [],
            meetings: [],
            notifications: [],
            notification_count: 0,
            updates: [],
            has_calendar: false,
        };
    }

    _loadMenus() {
        const { apps, menuItems } = computeAppsAndMenuItems(this.menuService.getMenuAsTree("root"));
        const menuConfig = JSON.parse(user.settings?.homemenu_config || "null");
        if (menuConfig) {
            reorderApps(apps, menuConfig);
        }
        this.state.apps = apps;
        this.state.menuItems = menuItems;
    }

    async _loadData() {
        try {
            const data = await this.orm.silent.call("lux.launcher", "get_launcher_data", []);
            Object.assign(this.state.data, data);
        } catch (error) {
            // The launcher must stay usable (apps come from the menu service) even
            // if the information panel cannot be loaded.
            console.warn("Executive launcher: information panel unavailable", error);
        }
    }

    async refreshPanel() {
        this.state.loadingPanel = true;
        try {
            await this._loadData();
        } finally {
            this.state.loadingPanel = false;
        }
    }

    // ------------------------------------------------------------------
    // Apps
    // ------------------------------------------------------------------

    meta(app) {
        return this.state.data.apps[app.id] || this.state.data.apps[String(app.id)] || {};
    }

    appIcon(app) {
        return this.meta(app).icon || null;
    }

    appDescription(app) {
        return this.meta(app).description || _t("Open %s", app.label);
    }

    appDepartment(app) {
        const dep = this.meta(app).department;
        return DEPARTMENTS.some((d) => d.key === dep) ? dep : "admin";
    }

    get appById() {
        return Object.fromEntries(this.state.apps.map((app) => [app.id, app]));
    }

    get departmentGroups() {
        return DEPARTMENTS.map((dep) => ({
            ...dep,
            apps: this.state.apps.filter((app) => this.appDepartment(app) === dep.key),
        })).filter((group) => group.apps.length);
    }

    get isSearching() {
        return this.state.search.trim().length > 0;
    }

    get searchResults() {
        const query = this.state.search.trim();
        if (!query) {
            return { apps: [], menus: [] };
        }
        const apps = fuzzyLookup(query, this.state.apps, (app) => [app.label, this.appDescription(app)].join(" "));
        const menus = fuzzyLookup(query, this.state.menuItems, (item) => `${item.parents} ${item.label}`).slice(0, 8);
        return { apps, menus };
    }

    get visibleGroups() {
        const groups = this.departmentGroups;
        if (this.state.department === "all") {
            return groups;
        }
        return groups.filter((g) => g.key === this.state.department);
    }

    get settingsApp() {
        return this.state.apps.find((app) => app.xmlid === "base.menu_administration");
    }

    get discussApp() {
        return this.state.apps.find((app) => app.xmlid === "mail.menu_root_discuss");
    }

    isFavorite(app) {
        return this.state.data.preferences.favorites.includes(app.id);
    }

    get quickApps() {
        const prefs = this.state.data.preferences;
        const byId = this.appById;
        let ids = [];
        if (this.state.quickTab === "favorites") {
            ids = prefs.favorites;
        } else if (this.state.quickTab === "recent") {
            ids = prefs.recent;
        } else {
            ids = prefs.frequent.map((f) => f.id);
        }
        // Only apps the user can still see (rights may have changed since).
        return ids.map((id) => byId[id]).filter(Boolean);
    }

    frequentCount(app) {
        return this.state.data.preferences.frequent.find((f) => f.id === app.id)?.count || 0;
    }

    get quickTabs() {
        const prefs = this.state.data.preferences;
        return [
            { key: "favorites", icon: "star", label: _t("Favourites"), count: prefs.favorites.length },
            { key: "recent", icon: "history", label: _t("Recent"), count: prefs.recent.length },
            { key: "frequent", icon: "pulse", label: _t("Most used"), count: prefs.frequent.length },
        ];
    }

    get quickEmptyText() {
        return {
            favorites: _t("Pin an application with its star to keep it here."),
            recent: _t("Applications you open will appear here."),
            frequent: _t("Your most used applications will appear here."),
        }[this.state.quickTab];
    }

    async openApp(app, ev) {
        if (ev && (ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button === 1)) {
            return; // let the browser open the native href in a new tab
        }
        ev?.preventDefault();
        if (this.state.openingId) {
            return;
        }
        this.state.openingId = app.id;
        this.tracker.track(app.id);
        await new Promise((resolve) => setTimeout(resolve, 220));
        try {
            await this.menuService.selectMenu(app.id);
        } finally {
            if (this.state) {
                this.state.openingId = null;
            }
        }
    }

    async openMenuItem(item, ev) {
        if (ev && (ev.ctrlKey || ev.metaKey || ev.shiftKey)) {
            return;
        }
        ev?.preventDefault();
        this.tracker.track(item.appID);
        await this.menuService.selectMenu(item.id);
    }

    async toggleFavorite(app, ev) {
        ev.preventDefault();
        ev.stopPropagation();
        const prefs = await this.orm.call("lux.launcher.app.pref", "lux_toggle_favorite", [app.id]);
        this.state.data.preferences = prefs;
    }

    async clearHistory() {
        const prefs = await this.orm.call("lux.launcher.app.pref", "lux_clear_recent", []);
        this.state.data.preferences = prefs;
    }

    // ------------------------------------------------------------------
    // Search
    // ------------------------------------------------------------------

    onSearchInput(ev) {
        this.state.search = ev.target.value;
    }

    onSearchKeydown(ev) {
        if (ev.key === "Escape") {
            this.state.search = "";
            ev.target.blur();
        } else if (ev.key === "Enter") {
            const { apps, menus } = this.searchResults;
            if (apps.length) {
                this.openApp(apps[0]);
            } else if (menus.length) {
                this.openMenuItem(menus[0]);
            } else {
                this.openCommandPalette();
            }
        }
    }

    openCommandPalette() {
        const query = this.state.search.trim();
        this.commandService.openMainPalette(query ? { searchValue: query } : {});
    }

    clearSearch() {
        this.state.search = "";
        this.searchRef()?.focus();
    }

    _onGlobalKeydown(ev) {
        const target = ev.target;
        const typing = target && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
        if (typing || ev.ctrlKey || ev.metaKey || ev.altKey) {
            return;
        }
        if (ev.key === "/" || (ev.key.length === 1 && /[\p{L}\p{N}]/u.test(ev.key) && !document.querySelector(".modal, .o_command_palette"))) {
            const input = this.searchRef();
            if (input) {
                if (ev.key === "/") {
                    ev.preventDefault();
                }
                input.focus();
            }
        }
    }

    // ------------------------------------------------------------------
    // Navigation (sidebar)
    // ------------------------------------------------------------------

    get navItems() {
        return [
            { key: "home", icon: "home", label: _t("Home") },
            { key: "apps", icon: "grid", label: _t("My Applications") },
            { key: "favorites", icon: "star", label: _t("Favourites") },
            { key: "recent", icon: "history", label: _t("Recent Applications") },
            { key: "profile", icon: "user", label: _t("My Profile") },
            { key: "preferences", icon: "sliders", label: _t("Preferences") },
        ];
    }

    _scrollTo(id) {
        const container = this.scrollRef();
        const el = container?.querySelector(`[data-lux-section="${id}"]`);
        if (container && el) {
            const top = el.getBoundingClientRect().top - container.getBoundingClientRect().top + container.scrollTop - 84;
            container.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
            el.classList.remove("o_lux_flash");
            void el.offsetWidth;
            el.classList.add("o_lux_flash");
        }
    }

    onNav(item) {
        this.state.activeNav = item.key;
        this.state.sidebarOpen = false;
        switch (item.key) {
            case "home":
                this.scrollRef()?.scrollTo({ top: 0, behavior: "smooth" });
                break;
            case "apps":
                this.state.department = "all";
                this._scrollTo("apps");
                break;
            case "favorites":
            case "recent":
                this.state.quickTab = item.key;
                this._scrollTo("quick");
                break;
            case "profile":
                this._scrollTo("profile");
                break;
            case "preferences":
                this.openPreferences();
                break;
        }
    }

    toggleSidebar() {
        if (this.ui.isSmall || window.innerWidth < 992) {
            this.state.sidebarOpen = !this.state.sidebarOpen;
            return;
        }
        this.state.sidebarCollapsed = !this.state.sidebarCollapsed;
        window.localStorage.setItem(SIDEBAR_KEY, this.state.sidebarCollapsed ? "1" : "0");
    }

    selectDepartment(key) {
        this.state.department = this.state.department === key ? "all" : key;
        this.state.search = "";
        this._scrollTo("apps");
    }

    // ------------------------------------------------------------------
    // Actions
    // ------------------------------------------------------------------

    async openPreferences() {
        const action = await this.orm.call("res.users", "action_get");
        action.res_id = user.userId;
        await this.actionService.doAction(action);
    }

    openRecord(model, resId) {
        if (!model || !resId) {
            return;
        }
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: model,
            res_id: resId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openActivity(activity) {
        if (activity.res_model && activity.res_id) {
            this.openRecord(activity.res_model, activity.res_id);
        } else {
            this.openMyActivities();
        }
    }

    openMyActivities() {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: _t("My Activities"),
            res_model: "mail.activity",
            views: [[false, "list"], [false, "form"]],
            domain: [["user_id", "=", user.userId]],
            target: "current",
        });
    }

    openInbox() {
        this.actionService.doAction("mail.action_discuss");
    }

    openMessage(message) {
        if (message.res_model && message.res_id) {
            this.openRecord(message.res_model, message.res_id);
        } else {
            this.openInbox();
        }
    }

    openSettings(ev) {
        if (this.settingsApp) {
            this.openApp(this.settingsApp, ev);
        }
    }

    // ------------------------------------------------------------------
    // Systray (Odoo's own items, so messaging / activities / company switch /
    // user menu keep their exact native behaviour)
    // ------------------------------------------------------------------

    get systrayItems() {
        return systrayRegistry
            .getEntries()
            .map(([key, value]) => ({ key, ...value }))
            .filter((item) => ("isDisplayed" in item ? this.scope.run(() => item.isDisplayed(this.env)) : true))
            .reverse();
    }

    handleItemError(error, item) {
        item.isDisplayed = () => false;
        Promise.resolve().then(() => {
            throw error;
        });
    }

    // ------------------------------------------------------------------
    // Formatting
    // ------------------------------------------------------------------

    get firstName() {
        const name = (this.state.data.profile.name || user.name || "").trim();
        return name;
    }

    get initials() {
        return this.firstName
            .split(/\s+/)
            .slice(0, 2)
            .map((part) => part[0] || "")
            .join("")
            .toUpperCase();
    }

    get greeting() {
        const hour = DateTime.local().hour;
        if (hour < 5) {
            return _t("Working late");
        }
        if (hour < 12) {
            return _t("Good morning");
        }
        if (hour < 18) {
            return _t("Good afternoon");
        }
        return _t("Good evening");
    }

    get longDate() {
        return DateTime.local().toLocaleString({ weekday: "long", day: "numeric", month: "long", year: "numeric" });
    }

    get counts() {
        const c = this.state.data.activity_counts || {};
        return {
            overdue: c.overdue || 0,
            today: c.today || 0,
            planned: c.planned || 0,
            notifications: this.state.data.notification_count || 0,
        };
    }

    get pendingItems() {
        const tasks = this.state.data.tasks.map((task) => ({
            key: `t${task.id}`,
            title: task.name,
            subtitle: task.project,
            when: task.deadline ? this.relativeDate(task.deadline, true) : "",
            onClick: () => this.openRecord(task.res_model, task.res_id),
        }));
        const planned = this.state.data.pending.map((act) => ({
            key: `a${act.id}`,
            title: act.summary || act.type,
            subtitle: act.record,
            when: this.relativeDate(act.deadline),
            onClick: () => this.openActivity(act),
        }));
        return [...tasks, ...planned].slice(0, 6);
    }

    relativeDate(value, isDateTime = false) {
        if (!value) {
            return "";
        }
        const date = isDateTime ? deserializeDateTime(value) : deserializeDate(value);
        const days = Math.round(date.startOf("day").diff(DateTime.local().startOf("day"), "days").days);
        if (days === 0) {
            return _t("Today");
        }
        if (days === 1) {
            return _t("Tomorrow");
        }
        if (days === -1) {
            return _t("Yesterday");
        }
        if (days < 0) {
            return _t("%s days late", -days);
        }
        if (days < 7) {
            return date.toFormat("cccc");
        }
        return formatDate(date);
    }

    relativeTime(value) {
        if (!value) {
            return "";
        }
        return deserializeDateTime(value).toRelative() || "";
    }

    meetingTime(meeting) {
        const start = deserializeDateTime(meeting.start);
        const day = this.relativeDate(meeting.start, true);
        return meeting.allday ? `${day} · ${_t("All day")}` : `${day} · ${start.toLocaleString(DateTime.TIME_SIMPLE)}`;
    }

    modelLabel(message) {
        return message.record || "";
    }

    authorAvatar(message) {
        return message.author_id ? imageUrl("res.partner", message.author_id, "avatar_128") : null;
    }
}

registry.category("actions").add("lux_executive_launcher.launcher", ExecutiveLauncher);
