import { registry } from "@web/core/registry";

export const LAUNCHER_ACTION = "lux_executive_launcher.action_executive_launcher";

/**
 * Records application visits (recent / most used apps) for the current user.
 *
 * Visits are tracked whenever the current app changes, wherever the navigation
 * comes from (launcher, apps sidebar, URL, command palette...). Calls are
 * fire-and-forget and silent: tracking must never disturb navigation.
 */
export const launcherTrackerService = {
    dependencies: ["menu", "orm"],
    start(env, { menu, orm }) {
        let last = { id: null, time: 0 };

        function track(menuId) {
            const id = Number(menuId);
            if (!id) {
                return;
            }
            const now = Date.now();
            if (last.id === id && now - last.time < 5000) {
                return;
            }
            last = { id, time: now };
            orm.silent.call("lux.launcher.app.pref", "lux_track_visit", [id]).catch(() => {});
        }

        env.bus.addEventListener("MENUS:APP-CHANGED", () => track(menu.getCurrentApp()?.id));

        return { track };
    },
};

registry.category("services").add("lux_launcher_tracker", launcherTrackerService);
