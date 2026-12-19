import { patch } from "@web/core/utils/patch";
import { WebClient } from "@web/webclient/webclient";
import { NavBar } from "@web/webclient/navbar/navbar";

import { LAUNCHER_ACTION } from "./tracker_service";

/**
 * When there is nothing to restore from the URL and the user has no personal
 * home action (handled earlier by the action service), open the launcher
 * instead of the first app. Falls back to the standard behaviour on error.
 */
patch(WebClient.prototype, {
    async _loadDefaultApp() {
        try {
            return await this.actionService.doAction(LAUNCHER_ACTION, { clearBreadcrumbs: true });
        } catch (error) {
            console.warn("Executive launcher unavailable, falling back to the first app", error);
            return super._loadDefaultApp(...arguments);
        }
    },
});

/** The navbar "Home" button opens the launcher. */
patch(NavBar.prototype, {
    openExecutiveLauncher() {
        return this.actionService.doAction(LAUNCHER_ACTION, { clearBreadcrumbs: true });
    },
});
