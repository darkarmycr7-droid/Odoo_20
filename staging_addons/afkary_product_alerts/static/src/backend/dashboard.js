import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { formatCurrency } from "@web/core/currency";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { ControlPanel } from "@web/search/control_panel/control_panel";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

const LIVE = ["state", "in", ["active", "paused", "pending"]];
const ALERT = "afkary.product.alert";
const NOTIF = "afkary.product.alert.notification";

function kpiTarget(key) {
    const now = new Date();
    const monthStart = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-01 00:00:00`;
    return {
        subscriptions: [ALERT, [LIVE]],
        followers: [ALERT, [LIVE]],
        price_drop: [ALERT, [LIVE, ["alert_type", "=", "price_drop"]]],
        back_in_stock: [ALERT, [LIVE, ["alert_type", "=", "back_in_stock"]]],
        month_sent: [NOTIF, [["state", "=", "sent"], ["channel", "!=", "website"], ["kind", "!=", "digest"], ["sent_date", ">=", monthStart]]],
        clicks: [NOTIF, [["click_count", ">", 0]]],
        orders: [NOTIF, [["order_id", "!=", false]]],
        failed: [NOTIF, [["state", "=", "failed"]]],
    }[key];
}

/** Product Alerts > Analytics: headline figures and the most followed products. */
export class ProductAlertsDashboard extends Component {
    static template = "afkary_product_alerts.Dashboard";
    static components = { ControlPanel };

    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.state = proxy({ data: null });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.data = await this.orm.call("afkary.product.alert", "get_dashboard_data", []);
    }

    amount(value) {
        return formatCurrency(value || 0, this.state.data.currency_id);
    }

    maxCount(rows) {
        return Math.max(1, ...rows.map((r) => r.count));
    }

    openKpi(kpi) {
        const target = kpiTarget(kpi.key);
        if (!target) {
            return;
        }
        const [resModel, domain] = target;
        return this.actionService.doAction({
            type: "ir.actions.act_window",
            name: kpi.label,
            res_model: resModel,
            views: [[false, "list"], [false, "form"]],
            domain,
        });
    }

    openProduct(row, type) {
        const domain = [["product_tmpl_id", "=", row.id], ["state", "in", ["active", "paused", "pending"]]];
        if (type) {
            domain.push(["alert_type", "=", type]);
        }
        return this.actionService.doAction({
            type: "ir.actions.act_window",
            name: row.name,
            res_model: "afkary.product.alert",
            views: [[false, "list"], [false, "form"]],
            domain,
        });
    }
}

registry.category("actions").add("afkary_product_alerts.dashboard", ProductAlertsDashboard);
