import { Component, signal, t, useProps } from "@odoo/owl";
import { useChart } from "@web/core/utils/chart_hook";
import { chartInk, formatValue, seriesColor } from "../../utils/format";

const MAX_LABEL = 26;

function truncate(label) {
    label = String(label ?? "");
    return label.length > MAX_LABEL ? `${label.slice(0, MAX_LABEL - 1)}…` : label;
}

/**
 * A Chart.js chart built from the server's chart payload:
 *   { key, title, subtitle, type: line|bar|hbar, labels, datasets: [{label, data, slot}], unit, stacked }
 * One value axis only; colours follow the dataset slot; hover tooltips on every mark.
 */
export class ChartCard extends Component {
    static template = "afkary_advanced_reports.ChartCard";

    props = useProps({
        chart: t.object(),
        currencyId: t.number(),
        onPointClick: t.function().optional(),
    });

    showTable = signal(false);

    setup() {
        this.chartHandle = useChart(() => this.config);
    }

    toggleTable() {
        this.showTable.set(!this.showTable());
    }

    get chart() {
        return this.props.chart;
    }

    get isEmpty() {
        return !this.chart.labels.length || this.chart.datasets.every((ds) => ds.data.every((v) => !v));
    }

    get height() {
        if (this.chart.type === "hbar") {
            return Math.max(180, this.chart.labels.length * 30 + 60);
        }
        return 280;
    }

    get tableRows() {
        return this.chart.labels.map((label, index) => ({
            label,
            values: this.chart.datasets.map((ds) => this.format(ds.data[index])),
        }));
    }

    format(value, compact = false) {
        return formatValue(value, this.chart.unit, this.props.currencyId, { compact });
    }

    get config() {
        const chart = this.chart;
        const ink = chartInk();
        const horizontal = chart.type === "hbar";
        const isLine = chart.type === "line";
        const stacked = Boolean(chart.stacked);
        const multi = chart.datasets.length > 1;

        const datasets = chart.datasets.map((ds) => {
            const color = seriesColor(ds.slot || 1);
            if (isLine) {
                return {
                    label: ds.label,
                    data: ds.data,
                    borderColor: color,
                    backgroundColor: color,
                    borderWidth: 2,
                    pointRadius: 3,
                    pointHoverRadius: 6,
                    pointBorderColor: ink.surface,
                    pointBorderWidth: 2,
                    tension: 0.25,
                    fill: false,
                };
            }
            return {
                label: ds.label,
                data: ds.data,
                backgroundColor: color,
                hoverBackgroundColor: color,
                borderColor: ink.surface,
                borderWidth: stacked ? 1 : 0,
                borderRadius: 4,
                borderSkipped: "start",
                maxBarThickness: 26,
                categoryPercentage: 0.72,
                barPercentage: multi && !stacked ? 0.9 : 0.8,
            };
        });

        const valueAxis = {
            stacked,
            beginAtZero: true,
            grid: { color: ink.grid, drawTicks: false },
            border: { display: false },
            ticks: {
                color: ink.muted,
                padding: 6,
                maxTicksLimit: 6,
                // counts: whole-number ticks only (no "1, 1, 2, 2" on small values)
                precision: chart.unit === "number" ? 0 : undefined,
                callback: (value) => this.format(value, true),
            },
        };
        const categoryAxis = {
            stacked,
            grid: { display: false },
            border: { color: ink.grid },
            ticks: {
                color: ink.muted,
                autoSkip: !horizontal,
                maxRotation: 0,
                callback: function (value) {
                    return truncate(this.getLabelForValue(value));
                },
            },
        };

        return {
            type: isLine ? "line" : "bar",
            data: { labels: chart.labels, datasets },
            options: {
                indexAxis: horizontal ? "y" : "x",
                responsive: true,
                maintainAspectRatio: false,
                animation: { duration: 250 },
                interaction: isLine ? { mode: "index", intersect: false } : { mode: "nearest", intersect: true },
                scales: horizontal ? { x: valueAxis, y: categoryAxis } : { x: categoryAxis, y: valueAxis },
                plugins: {
                    legend: {
                        display: multi,
                        position: "top",
                        align: "end",
                        labels: { color: ink.text, usePointStyle: true, pointStyle: "rectRounded", boxWidth: 8, boxHeight: 8 },
                    },
                    tooltip: {
                        backgroundColor: ink.surface,
                        titleColor: ink.text,
                        bodyColor: ink.text,
                        borderColor: ink.grid,
                        borderWidth: 1,
                        padding: 10,
                        usePointStyle: true,
                        callbacks: {
                            label: (item) => ` ${item.dataset.label}: ${this.format(item.raw)}`,
                        },
                    },
                },
                onHover: (event, elements) => {
                    const clickable = this.props.onPointClick && elements.length;
                    event.native.target.style.cursor = clickable ? "pointer" : "default";
                },
                onClick: (event, elements) => {
                    if (this.props.onPointClick && elements.length) {
                        this.props.onPointClick(chart, elements[0].index);
                    }
                },
            },
        };
    }
}
