import { Component, t, useProps } from "@odoo/owl";
import { formatValue } from "../../utils/format";

const NUMERIC = new Set(["monetary", "float", "integer", "number", "percent"]);

/** Paginated report table: totals row, clickable rows (drill-down), server-side paging/sorting. */
export class DataTable extends Component {
    static template = "afkary_advanced_reports.DataTable";

    props = useProps({
        columns: t.array(),
        rows: t.array(),
        totals: t.object(),
        count: t.number(),
        offset: t.number(),
        limit: t.number(),
        currencyId: t.number(),
        order: t.string().optional(),
        onPage: t.function(),
        onSort: t.function().optional(),
        onRowClick: t.function().optional(),
    });

    rowClass(row) {
        // statement rows: section headers, subtotals and grand totals (row._style)
        const classes = { "afk-row-link": Boolean(row._drill) };
        if (row._style) {
            classes[`afk-row-${row._style}`] = true;
        }
        return classes;
    }

    isNumeric(column) {
        return NUMERIC.has(column.type);
    }

    cell(row, column) {
        // detail rows that are not converted carry their own (company) currency
        return formatValue(row[column.key], column.type, row._currency_id || this.props.currencyId);
    }

    total(column) {
        if (!column.total || !(column.key in this.props.totals)) {
            return "";
        }
        return formatValue(this.props.totals[column.key], column.type, this.props.currencyId);
    }

    get hasTotals() {
        return this.props.columns.some((column) => column.total);
    }

    get rangeLabel() {
        if (!this.props.count) {
            return "0";
        }
        const end = Math.min(this.props.offset + this.props.rows.length, this.props.count);
        return `${this.props.offset + 1}–${end} / ${this.props.count}`;
    }

    get hasPrevious() {
        return this.props.offset > 0;
    }

    get hasNext() {
        return this.props.offset + this.props.limit < this.props.count;
    }

    previous() {
        this.props.onPage(Math.max(this.props.offset - this.props.limit, 0));
    }

    next() {
        this.props.onPage(this.props.offset + this.props.limit);
    }

    sortIcon(column) {
        if (!column.sortable) {
            return "";
        }
        if (this.props.order === `${column.sortable} desc`) {
            return "arrow_drop_down";
        }
        if (this.props.order === `${column.sortable} asc`) {
            return "arrow_drop_up";
        }
        return "swap_vert";
    }

    sort(column) {
        if (!column.sortable || !this.props.onSort) {
            return;
        }
        // first click: largest first for figures, A→Z for text
        const current = this.props.order;
        let direction = this.isNumeric(column) ? "desc" : "asc";
        if (current === `${column.sortable} desc`) {
            direction = "asc";
        } else if (current === `${column.sortable} asc`) {
            direction = "desc";
        }
        this.props.onSort(`${column.sortable} ${direction}`);
    }

    open(row) {
        if (row._drill && this.props.onRowClick) {
            this.props.onRowClick(row);
        }
    }
}
