import { Component, onWillUpdateProps, proxy, t, useProps } from "@odoo/owl";
import { MultiRecordSelector } from "@web/core/record_selectors/multi_record_selector";

/**
 * Filters of one report. Only the filters the report declares are shown
 * (the server already dropped those whose application is not installed).
 * Edits stay local until "Apply"; "Reset" restores the report defaults.
 */
export class FilterBar extends Component {
    static template = "afkary_advanced_reports.FilterBar";
    static components = { MultiRecordSelector };

    props = useProps({
        filters: t.array(),
        periods: t.array(),
        value: t.object(),
        onApply: t.function(),
        onReset: t.function(),
        // effective dates of the last run, to prefill a custom range
        defaultDates: t.object().optional(),
    });

    setup() {
        this.state = proxy({ ...this.props.value });
        onWillUpdateProps((next) => {
            for (const key of Object.keys(this.state)) {
                delete this.state[key];
            }
            Object.assign(this.state, next.value);
        });
    }

    get dirty() {
        return JSON.stringify(this.normalized) !== JSON.stringify(this.props.value);
    }

    get normalized() {
        const value = { ...this.state };
        if (value.period !== "custom") {
            delete value.date_from;
            delete value.date_to;
        }
        return value;
    }

    ids(field) {
        return this.state[field] || [];
    }

    setIds(field, ids) {
        this.state[field] = ids;
    }

    setValue(field, value) {
        this.state[field] = value;
    }

    setPeriod(period) {
        this.state.period = period;
        if (period === "custom" && !this.state.date_from) {
            this.state.date_from = this.props.defaultDates?.date_from || false;
            this.state.date_to = this.props.defaultDates?.date_to || false;
        }
    }

    apply() {
        this.props.onApply(this.normalized);
    }

    reset() {
        this.props.onReset();
    }
}
