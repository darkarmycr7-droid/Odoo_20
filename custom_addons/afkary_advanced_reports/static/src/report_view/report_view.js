import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { download } from "@web/core/network/download";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { ControlPanel } from "@web/search/control_panel/control_panel";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { ChartCard } from "../components/chart_card/chart_card";
import { DataTable } from "../components/data_table/data_table";
import { FilterBar } from "../components/filter_bar/filter_bar";
import { KpiCard } from "../components/kpi_card/kpi_card";

const DEFAULT_FILTERS = { period: "this_month" };

/**
 * Generic report screen, also used for the dashboard (report key "dashboard").
 * All figures come from afkary.report.engine; nothing is computed here.
 */
export class ReportView extends Component {
    static template = "afkary_advanced_reports.ReportView";
    static components = { ControlPanel, FilterBar, KpiCard, ChartCard, DataTable };

    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.notification = useService("notification");

        const restored = this.props.state?.afkReport;
        this.state = proxy({
            meta: null,
            data: null,
            filters: restored?.filters || { ...DEFAULT_FILTERS },
            offset: restored?.offset || 0,
            order: restored?.order || null,
            loading: true,
            error: null,
            // saved configurations panel
            savedOpen: false,
            configs: [],
            activeConfig: restored?.activeConfig || null,
            saveName: "",
            saveShared: false,
            saveDefault: false,
            exporting: null,
        });

        useSetupAction({
            getLocalState: () => ({
                afkReport: {
                    filters: this.state.filters, offset: this.state.offset, order: this.state.order,
                    activeConfig: this.state.activeConfig,
                },
            }),
        });

        onWillStart(async () => {
            if (!this.reportKey) {
                this.state.error = _t("No report selected.");
                this.state.loading = false;
                return;
            }
            try {
                this.state.meta = await this.orm.call("afkary.report.engine", "get_report_meta", [
                    this.reportKey, this.props.action.params?.config_id || null,
                ]);
                this.state.configs = this.state.meta.configs || [];
                // a saved configuration asked for (or the user's default), unless coming back to this screen
                const config = this.state.meta.config;
                if (config && !restored) {
                    this.state.filters = { ...DEFAULT_FILTERS, ...config.filters };
                    this.state.order = config.order || null;
                    this.state.activeConfig = config.id;
                }
            } catch (error) {
                this.state.error = error.data?.message || error.message;
                this.state.loading = false;
                return;
            }
            await this.load();
        });
    }

    get reportKey() {
        const action = this.props.action;
        if (action.tag === "afkary_reports.dashboard") {
            return "dashboard";
        }
        return action.params?.key || action.context?.report_key || null;
    }

    get isDashboard() {
        return this.reportKey === "dashboard";
    }

    get data() {
        return this.state.data;
    }

    get header() {
        return this.state.data?.header;
    }

    get currencyId() {
        return this.header?.currency_id || user.activeCompany?.currency_id || 1;
    }

    get logoUrl() {
        return this.header ? `/web/image/res.company/${this.header.company_id}/logo` : "";
    }

    get dateRange() {
        const h = this.header;
        if (!h) {
            return "";
        }
        const fmt = (iso) => luxon.DateTime.fromISO(iso).toLocaleString(luxon.DateTime.DATE_MED);
        return h.date_from === h.date_to ? fmt(h.date_from) : `${fmt(h.date_from)} – ${fmt(h.date_to)}`;
    }

    get previousRange() {
        const h = this.header;
        if (!h) {
            return "";
        }
        const fmt = (iso) => luxon.DateTime.fromISO(iso).toLocaleString(luxon.DateTime.DATE_MED);
        return h.prev_from === h.prev_to ? fmt(h.prev_from) : `${fmt(h.prev_from)} – ${fmt(h.prev_to)}`;
    }

    get generatedAt() {
        const iso = this.header?.generated_at;
        return iso ? luxon.DateTime.fromSQL(iso).toLocaleString(luxon.DateTime.DATETIME_MED) : "";
    }

    get companiesLabel() {
        const companies = this.header?.companies || [];
        return companies.length > 3 ? _t("%s companies", companies.length) : companies.join(", ");
    }

    async load() {
        this.state.loading = true;
        try {
            const limit = this.state.meta?.page_size || 80;
            this.state.data = await this.orm.call("afkary.report.engine", "run_report", [
                this.reportKey,
                this.state.filters,
                this.state.offset,
                limit,
                this.state.order,
            ]);
            this.state.error = null;
        } catch (error) {
            this.state.error = error.data?.message || error.message;
        } finally {
            this.state.loading = false;
        }
    }

    applyFilters(filters) {
        this.state.filters = filters;
        this.state.offset = 0;
        return this.load();
    }

    resetFilters() {
        this.state.filters = { ...DEFAULT_FILTERS };
        this.state.offset = 0;
        this.state.order = null;
        this.state.activeConfig = null;
        return this.load();
    }

    // -- exports ------------------------------------------------------------
    get canExport() {
        return Boolean(this.state.meta?.can_export);
    }

    async exportAs(fileFormat) {
        this.state.exporting = fileFormat;
        try {
            await download({
                url: "/afkary_reports/export",
                data: {
                    key: this.reportKey,
                    file_format: fileFormat,
                    filters: JSON.stringify(this.state.filters),
                    order: this.data?.order || this.state.order || "",
                },
            });
        } finally {
            this.state.exporting = null;
        }
    }

    // -- saved configurations ------------------------------------------------
    get activeConfigName() {
        return this.state.configs.find((c) => c.id === this.state.activeConfig)?.name || "";
    }

    toggleSaved() {
        this.state.savedOpen = !this.state.savedOpen;
        if (this.state.savedOpen) {
            const active = this.state.configs.find((c) => c.id === this.state.activeConfig && c.mine);
            this.state.saveName = active?.name || "";
            this.state.saveShared = active?.shared || false;
            this.state.saveDefault = active?.is_default || false;
        }
    }

    applyConfig(config) {
        this.state.filters = { ...DEFAULT_FILTERS, ...config.filters };
        this.state.order = config.order || null;
        this.state.offset = 0;
        this.state.activeConfig = config.id;
        this.state.savedOpen = false;
        return this.load();
    }

    async refreshConfigs() {
        this.state.configs = await this.orm.call("afkary.report.engine", "get_configs", [this.reportKey]);
    }

    async saveConfig() {
        const name = this.state.saveName.trim();
        if (!name) {
            this.notification.add(_t("Give the configuration a name."), { type: "warning" });
            return;
        }
        const existing = this.state.configs.find((c) => c.mine && c.name === name);
        const id = await this.orm.call("afkary.report.engine", "save_config", [this.reportKey, name], {
            filters: this.state.filters,
            order: this.data?.order || this.state.order || null,
            shared: this.state.saveShared,
            is_default: this.state.saveDefault,
            config_id: existing?.id || null,
        });
        this.state.activeConfig = id;
        await this.refreshConfigs();
        this.state.savedOpen = false;
        this.notification.add(existing ? _t("Configuration updated.") : _t("Configuration saved."), { type: "success" });
    }

    async deleteConfig(config) {
        await this.orm.call("afkary.report.engine", "delete_config", [config.id]);
        if (this.state.activeConfig === config.id) {
            this.state.activeConfig = null;
        }
        await this.refreshConfigs();
    }

    // -- scheduled emails --------------------------------------------------
    schedule() {
        const title = this.header?.title || this.state.meta.title;
        return this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "afkary.report.schedule",
            views: [[false, "form"]],
            target: "new",
            name: _t("Schedule by Email"),
            context: {
                default_name: title,
                default_definition_id: this.state.meta.definition_id,
                default_config_id: this.state.activeConfig || false,
                default_filters: this.state.filters,
                default_order: this.data?.order || this.state.order || false,
                default_recipient_ids: [user.userId],
            },
        });
    }

    setPage(offset) {
        this.state.offset = offset;
        return this.load();
    }

    setOrder(order) {
        this.state.order = order;
        this.state.offset = 0;
        return this.load();
    }

    drill(action) {
        return this.actionService.doAction(action);
    }

    openRow(row) {
        return this.drill(row._drill);
    }
}

registry.category("actions").add("afkary_reports.report", ReportView);
registry.category("actions").add("afkary_reports.dashboard", ReportView);
