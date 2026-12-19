import { Component, t, useProps } from "@odoo/owl";
import { formatGrowth, formatValue } from "../../utils/format";

/** One headline figure, its comparison with the previous period, and a drill-down. */
export class KpiCard extends Component {
    static template = "afkary_advanced_reports.KpiCard";

    props = useProps({
        kpi: t.object(),
        currencyId: t.number(),
        onDrill: t.function().optional(),
    });

    get kpi() {
        return this.props.kpi;
    }

    get value() {
        return formatValue(this.kpi.value, this.kpi.unit, this.props.currencyId);
    }

    get previous() {
        return formatValue(this.kpi.previous, this.kpi.unit, this.props.currencyId);
    }

    get growth() {
        return formatGrowth(this.kpi.growth);
    }

    get trendClass() {
        const g = this.kpi.growth;
        if (g === null || g === undefined || Math.abs(g) < 0.05) {
            return "afk-trend-flat";
        }
        const good = (g > 0) === (this.kpi.higher_is_better !== false);
        return good ? "afk-trend-good" : "afk-trend-bad";
    }

    get trendIcon() {
        const g = this.kpi.growth;
        if (this.trendClass === "afk-trend-flat") {
            return "remove";
        }
        return g > 0 ? "arrow_upward" : "arrow_downward";
    }

    get details() {
        return (this.kpi.detail || []).map(([label, value]) => ({
            label,
            value: formatValue(value, this.kpi.unit, this.props.currencyId),
        }));
    }

    get clickable() {
        return Boolean(this.kpi.drill && this.props.onDrill);
    }

    open() {
        if (this.clickable) {
            this.props.onDrill(this.kpi.drill);
        }
    }
}
