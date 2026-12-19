import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { ControlPanel } from "@web/search/control_panel/control_panel";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

/** Report catalog: categories and the reports the user may open. */
export class ReportHub extends Component {
    static template = "afkary_advanced_reports.ReportHub";
    static components = { ControlPanel };

    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.state = proxy({ catalog: null, search: "" });
        onWillStart(async () => {
            this.state.catalog = await this.orm.call("afkary.report.engine", "get_catalog", []);
        });
    }

    get categoryCode() {
        return this.props.action.params?.category || null;
    }

    get categories() {
        const term = this.state.search.trim().toLowerCase();
        return (this.state.catalog?.categories || [])
            .filter((category) => !this.categoryCode || category.code === this.categoryCode)
            .map((category) => ({
                ...category,
                reports: category.reports.filter((report) => !term || report.name.toLowerCase().includes(term)),
                availableCount: category.reports.filter((report) => report.available).length,
            }))
            .filter((category) => category.reports.length);
    }

    onSearch(ev) {
        this.state.search = ev.target.value;
    }

    open(report) {
        if (!report.available) {
            return;
        }
        return this.actionService.doAction({
            type: "ir.actions.client",
            tag: "afkary_reports.report",
            name: report.name,
            params: { key: report.key },
        });
    }
}

registry.category("actions").add("afkary_reports.hub", ReportHub);
