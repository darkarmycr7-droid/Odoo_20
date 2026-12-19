""" HR reports: employees, attendance, time off and expenses.

Each report needs its Odoo app (Employees, Attendances, Time Off, Expenses)
and is unavailable otherwise. Records are read with the user's own Odoo
rights: an HR reporting user who is not an Odoo HR officer sees only what Odoo
lets them see (their own attendances, their team's time off...), and fields
Odoo restricts to HR officers (contract dates) appear only for them. Private
employee data (home address, private contact details, birthday, wage) is
never shown. Payroll is not part of Odoo Community: no payroll report.
"""
from odoo import fields
from odoo.tools.translate import LazyTranslate

from .generic import DetailReport, GroupedReport, M, column, ratio
from .period import tr
from .registry import BaseReport, register

_lt = LazyTranslate(__name__)


class HRFilters:
    filters = ('period', 'company', 'branch', 'department', 'employee')
    employee_field = 'employee_id'
    company_field = 'employee_id.company_id'

    def hr_domain(self):
        ctx = self.ctx
        domain = ctx.company_domain(self.company_field) + ctx.in_domain('employee_ids', self.employee_field)
        if ctx.ids('department_ids'):
            domain.append((self.department_field, 'child_of', ctx.ids('department_ids')))
        return domain

    @property
    def department_field(self):
        return f'{self.employee_field}.department_id'


class HRGrouped(HRFilters, GroupedReport):
    dimensions = {}
    filter_labels = {'dimension': _lt("Group by")}
    compare = share = True

    @classmethod
    def selection_options(cls, env, name):
        if name == 'dimension':
            return [[k, tr(env, v[1])] for k, v in cls.dimensions.items()]
        if name == 'approval':
            return cls.approval_options(env)
        return []

    @property
    def dimension(self):
        value = self.ctx.raw.get('dimension')
        return value if value in self.dimensions else next(iter(self.dimensions))

    @property
    def chronological(self):
        return ':' in self.get_groupby()

    def get_groupby(self):
        return self.dimensions[self.dimension][0]

    def get_group_label(self):
        return tr(self.env, self.dimensions[self.dimension][1])


# ----------------------------------------------------------------------
# Employees
# ----------------------------------------------------------------------
@register
class EmployeeList(HRFilters, DetailReport):
    key = 'hr_employee_list'
    title = _lt("Employee List")
    model = 'hr.employee'
    required_models = ('hr.employee',)
    filters = ('company', 'branch', 'department')
    employee_field = 'id'
    company_field = 'company_id'
    department_field = 'department_id'
    snapshot = True
    default_order = 'name, id'
    page_size = 100
    BASE_SPEC = (
        ('name', _lt("Employee"), 'char', False),
        ('job_title', _lt("Job Title"), 'char', False),
        ('department_id', _lt("Department"), 'char', False),
        ('parent_id', _lt("Manager"), 'char', False),
        ('company_id', _lt("Company"), 'char', False),
        ('work_email', _lt("Work Email"), 'char', False),
        ('work_phone', _lt("Work Phone"), 'char', False),
        ('work_location_id', _lt("Work Location"), 'char', False),
        ('first_contract_date', _lt("Joined"), 'date', False),
    )

    def get_fields_spec(self):
        """ Only fields the user may read in Odoo (contract dates are for HR officers). """
        Employee = self.env['hr.employee']
        return tuple(spec for spec in self.BASE_SPEC if spec[0] in Employee._fields
                     and (not Employee._fields[spec[0]].groups or self.env.user.has_groups(Employee._fields[spec[0]].groups)))

    def sortable(self, key):
        return key if key in ('name', 'first_contract_date') and key in {s[0] for s in self.get_fields_spec()} else None

    def domain(self, previous=False):
        return self.hr_domain()

    def kpis(self):
        env = self.env
        Employee = env['hr.employee']
        domain = self.domain()
        [(count, departments, managers)] = Employee._read_group(domain, [], ['__count', 'department_id:count_distinct',
                                                                             'parent_id:count_distinct'])
        without = Employee.search_count(domain + [('department_id', '=', False)])
        return [
            {'key': 'employees', 'label': env._("Employees"), 'unit': 'number', 'value': count, 'comparable': False},
            {'key': 'departments', 'label': env._("Departments"), 'unit': 'number', 'value': departments, 'comparable': False},
            {'key': 'managers', 'label': env._("Managers"), 'unit': 'number', 'value': managers, 'comparable': False},
            {'key': 'without', 'label': env._("Without Department"), 'unit': 'number', 'value': without,
             'comparable': False, 'higher_is_better': False},
        ]

    def charts(self):
        groups = self.env['hr.employee']._read_group(self.domain(), ['department_id'], ['__count'], order='__count desc')
        return [{
            'key': 'departments', 'title': self.env._("Employees by department"), 'subtitle': '', 'type': 'hbar',
            'unit': 'number', 'labels': [d.display_name if d else self.env._("No department") for d, _n in groups[:10]],
            'datasets': [{'label': self.env._("Employees"), 'data': [n for _d, n in groups[:10]], 'slot': 1}],
        }] if groups else []

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        result['notes'] = [self.env._("Active employees of the selected companies (sub-departments included). Private "
                                      "details (home address, private contacts, birthday, wage) are not shown.")]
        return result


@register
class DepartmentEmployees(HRFilters, BaseReport):
    key = 'hr_department_wise_employee_report'
    title = _lt("Department-wise Employee Report")
    required_models = ('hr.employee',)
    filters = ('period', 'company', 'branch', 'department')

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        Employee = env['hr.employee']
        emp_domain = ctx.company_domain('company_id')
        if ctx.ids('department_ids'):
            emp_domain.append(('department_id', 'child_of', ctx.ids('department_ids')))
        rows = {}

        def row(department):
            key = department.id or 0
            if key not in rows:
                rows[key] = {'id': key, 'group': department.display_name if department else env._("No department"),
                             'employees': 0, 'managers': 0}
            return rows[key]
        for department, count, managers in Employee._read_group(emp_domain, ['department_id'], ['__count', 'parent_id:count_distinct']):
            row(department).update(employees=count, managers=managers,
                                   _drill=self.act_window(row(department)['group'], 'hr.employee',
                                                          emp_domain + [('department_id', '=', department.id or False)],
                                                          views=('list', 'form')))
        columns = [column('group', env._("Department"), 'char'), column('employees', env._("Employees"), 'integer', total=True)]
        notes = [env._("Active employees by department today, with their attendance, time off and expenses in the "
                       "period (when those apps are installed and your Odoo rights allow).")]
        if 'first_contract_date' in Employee._fields and env.user.has_groups(Employee._fields['first_contract_date'].groups or 'base.group_user'):
            for department, count in Employee._read_group(emp_domain + [('first_contract_date', '>=', ctx.date_from),
                                                                         ('first_contract_date', '<=', ctx.date_to)],
                                                          ['department_id'], ['__count']):
                row(department)['joined'] = count
            columns.append(column('joined', env._("Joined in Period"), 'integer', total=True))
        extra = (
            ('hr.attendance', 'hours', env._("Attendance Hours"), 'float', 'employee_id.department_id', 'worked_hours:sum',
             [('state', '!=', 'refused')] + ctx.date_domain('check_in'), 'employee_id.company_id'),
            ('hr.leave', 'leave_days', env._("Time Off Days (approved)"), 'float', 'department_id', 'number_of_days:sum',
             [('state', '=', 'validate')] + ctx.date_domain('request_date_from', is_datetime=False), 'employee_company_id'),
            ('hr.expense', 'expenses', env._("Expenses"), 'monetary', 'department_id', 'total_amount:sum_currency',
             [('state', 'not in', ('draft', 'refused'))] + ctx.date_domain('date', is_datetime=False), 'company_id'),
        )
        for model, key, label, kind, groupby, agg, domain, company_field in extra:
            if model not in env:
                continue
            if model == 'hr.attendance' and 'state' not in env[model]._fields:
                domain = domain[1:]
            dept_domain = [(groupby, 'child_of', ctx.ids('department_ids'))] if ctx.ids('department_ids') else []
            groups = self.safe(env[model]._read_group, domain + ctx.company_domain(company_field) + dept_domain,
                               [groupby], [agg])
            if groups is None:
                notes.append(env._("%s: not shown, your Odoo access rights do not allow it.", label))
                continue
            for department, value in groups:
                row(department)[key] = value or 0.0
            columns.append(column(key, label, kind, total=True))
        keys = [c['key'] for c in columns[1:]]
        result = sorted(rows.values(), key=lambda r: (-r.get('employees', 0), r['group']))
        for r in result:
            for k in keys:
                r.setdefault(k, 0)
            if 'hours' in r and r['employees']:
                r['hours_per_employee'] = r['hours'] / r['employees']
        if 'hours' in keys:
            columns.insert(columns.index(next(c for c in columns if c['key'] == 'hours')) + 1,
                           column('hours_per_employee', env._("Hours per Employee"), 'float'))
        totals = {k: sum(r.get(k) or 0 for r in result) for k in keys}
        return {
            'kpis': [
                {'key': 'employees', 'label': env._("Employees"), 'unit': 'number', 'value': totals.get('employees', 0), 'comparable': False},
                {'key': 'departments', 'label': env._("Departments"), 'unit': 'number', 'value': sum(1 for r in result if r['id']),
                 'comparable': False},
            ] + ([{'key': 'hours', 'label': env._("Attendance Hours"), 'unit': 'float', 'value': totals['hours'], 'comparable': False}]
                 if 'hours' in totals else []),
            'charts': [{
                'key': 'headcount', 'title': env._("Employees by department"), 'subtitle': '', 'type': 'hbar', 'unit': 'number',
                'labels': [r['group'] for r in result[:10]],
                'datasets': [{'label': env._("Employees"), 'data': [r['employees'] for r in result[:10]], 'slot': 1}],
            }] if result else [],
            'columns': columns, 'rows': result[offset:offset + limit], 'totals': totals, 'count': len(result),
            'notes': notes,
        }


# ----------------------------------------------------------------------
# Attendance
# ----------------------------------------------------------------------
@register
class AttendanceReport(HRGrouped):
    key = 'hr_attendance_report'
    title = _lt("Attendance Report")
    model = 'hr.attendance'
    required_models = ('hr.attendance',)
    filters = ('period', 'company', 'branch', 'department', 'employee', 'dimension')
    dimensions = {
        'employee': ('employee_id', _lt("Employee")),
        'department': ('employee_id.department_id', _lt("Department")),
        'day': ('check_in:day', _lt("Day")),
        'week': ('check_in:week', _lt("Week")),
        'month': ('check_in:month', _lt("Month")),
    }
    sort_key = 'hours'
    empty_label = _lt("No department")
    notes = (_lt("Attendances checked in during the period (refused attendances excluded). Hours worked as computed "
                 "by Odoo (breaks deducted); an employee still checked in counts no hours yet. Days = distinct days "
                 "with an attendance."),)

    def domain(self, previous=False):
        domain = self.hr_domain() + self.ctx.date_domain('check_in', previous=previous)
        if 'state' in self.env['hr.attendance']._fields:
            domain.append(('state', '!=', 'refused'))
        return domain

    def get_measures(self):
        return [
            M('employees', _lt("Employees"), 'employee_id:count_distinct', 'integer', total=False, kpi=True),
            M('attendances', _lt("Attendances"), '__count', 'integer', kpi=True),
            M('days', _lt("Days"), 'date:count_distinct', 'integer', total=False),
            M('hours', _lt("Hours Worked"), 'worked_hours:sum', 'float', kpi=True),
            M('breaks', _lt("Break Hours"), 'break_duration:sum', 'float'),
            M('per_day', _lt("Hours per Day"), kind='float', total=False,
              derive=lambda v: ratio(v.get('hours'), v.get('days'))),
        ]

    def kpis(self, measures, totals, prev_totals):
        kpis = super().kpis(measures, totals, prev_totals)
        open_count = self.env['hr.attendance'].search_count(self.domain() + [('check_out', '=', False)])
        kpis.append({'key': 'open', 'label': self.env._("Still Checked In"), 'unit': 'number', 'value': open_count,
                     'comparable': False})
        return kpis


# ----------------------------------------------------------------------
# Time off
# ----------------------------------------------------------------------
LEAVE_STATES = {
    'approved': ('validate',),
    'pending': ('confirm', 'validate1'),
    'open': ('confirm', 'validate1', 'validate'),
    'refused': ('refuse', 'cancel'),
}


@register
class LeaveReport(HRGrouped):
    key = 'hr_leave_report'
    title = _lt("Leave Report")
    model = 'hr.leave'
    required_models = ('hr.leave',)
    filters = ('period', 'company', 'branch', 'department', 'employee', 'dimension', 'approval')
    company_field = 'employee_company_id'
    dimensions = {
        'employee': ('employee_id', _lt("Employee")),
        'department': ('department_id', _lt("Department")),
        'type': ('work_entry_type_id', _lt("Time Off Type")),
        'month': ('request_date_from:month', _lt("Month")),
    }
    sort_key = 'days'
    empty_label = _lt("None")
    notes = (_lt("Time off requests starting in the period: a request is counted once, in full, in the period where "
                 "it starts. Days and hours as computed by Odoo on each request (working days only)."),)

    @property
    def department_field(self):
        return 'department_id'

    @classmethod
    def approval_options(cls, env):
        return [['approved', env._("Approved")], ['pending', env._("Waiting for approval")],
                ['open', env._("Approved and waiting")], ['refused', env._("Refused or cancelled")]]

    @property
    def states(self):
        return LEAVE_STATES.get(self.ctx.raw.get('approval'), LEAVE_STATES['approved'])

    def domain(self, previous=False):
        return (self.hr_domain() + [('state', 'in', self.states)]
                + self.ctx.date_domain('request_date_from', is_datetime=False, previous=previous))

    def get_measures(self):
        return [
            M('requests', _lt("Requests"), '__count', 'integer', kpi=True),
            M('employees', _lt("Employees"), 'employee_id:count_distinct', 'integer', total=False, kpi=True),
            M('days', _lt("Days"), 'number_of_days:sum', 'float', kpi=True, higher_is_better=False),
            M('hours', _lt("Hours"), 'number_of_hours:sum', 'float'),
        ]

    def kpis(self, measures, totals, prev_totals):
        kpis = super().kpis(measures, totals, prev_totals)
        env, ctx = self.env, self.ctx
        today = [('state', '=', 'validate'), ('request_date_from', '<=', ctx.today), ('request_date_to', '>=', ctx.today)]
        [(away,)] = env['hr.leave']._read_group(self.hr_domain() + today, [], ['employee_id:count_distinct'])
        pending = env['hr.leave'].search_count(self.hr_domain() + [('state', 'in', LEAVE_STATES['pending'])])
        kpis += [
            {'key': 'away', 'label': env._("On Time Off Today"), 'unit': 'number', 'value': away, 'comparable': False},
            {'key': 'pending', 'label': env._("Waiting for Approval (all dates)"), 'unit': 'number', 'value': pending,
             'comparable': False, 'higher_is_better': False},
        ]
        return kpis


# ----------------------------------------------------------------------
# Expenses
# ----------------------------------------------------------------------
EXPENSE_STATES = {
    'submitted': ('submitted', 'approved', 'posted', 'in_payment', 'paid'),
    'approved': ('approved', 'posted', 'in_payment', 'paid'),
    'paid': ('paid',),
    'to_approve': ('submitted',),
    'all': ('draft', 'submitted', 'approved', 'posted', 'in_payment', 'paid'),
}


class ExpenseMixin(HRFilters):
    model = 'hr.expense'
    required_models = ('hr.expense',)
    company_field = 'company_id'

    @property
    def department_field(self):
        return 'department_id'

    @classmethod
    def approval_options(cls, env):
        return [['submitted', env._("Submitted, approved or paid")], ['approved', env._("Approved or paid")],
                ['paid', env._("Paid")], ['to_approve', env._("Waiting for approval")],
                ['all', env._("All except refused (drafts included)")]]

    @property
    def states(self):
        return EXPENSE_STATES.get(self.ctx.raw.get('approval'), EXPENSE_STATES['submitted'])

    def domain(self, previous=False):
        return (self.hr_domain() + [('state', 'in', self.states)]
                + self.ctx.date_domain('date', is_datetime=False, previous=previous))

    def expense_note(self):
        return self.env._("Employee expenses by expense date, in each company's currency converted to the report "
                          "currency (amounts include taxes unless stated). Refused expenses are never counted.")


@register
class EmployeeExpenses(ExpenseMixin, DetailReport):
    key = 'hr_employee_expense_report'
    title = _lt("Employee Expense Report")
    filters = ('period', 'company', 'branch', 'department', 'employee', 'approval')
    default_order = 'date desc, id desc'
    currency_field = 'company_currency_id'
    fields_spec = (
        ('date', _lt("Date"), 'date', False),
        ('employee_id', _lt("Employee"), 'char', False),
        ('name', _lt("Description"), 'char', False),
        ('product_id', _lt("Category"), 'char', False),
        ('payment_mode', _lt("Paid By"), 'char', False),
        ('tax_amount', _lt("Tax"), 'monetary', True),
        ('total_amount', _lt("Total"), 'monetary', True),
        ('state', _lt("Status"), 'char', False),
    )
    # untaxed derived: Odoo 20 stores untaxed_amount in the expense currency, total and tax in the company currency
    derived = (('untaxed', _lt("Untaxed"), 'monetary', True,
                lambda r: (r.get('total_amount') or 0.0) - (r.get('tax_amount') or 0.0)),)
    kpi_measures = (
        ('count', _lt("Expenses"), '__count', 'integer', True),
        ('total', _lt("Total Expenses"), 'total_amount:sum_currency', 'monetary', False),
    )

    @classmethod
    def selection_options(cls, env, name):
        return cls.approval_options(env) if name == 'approval' else []

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        Expense = self.env['hr.expense']
        labels = {f: dict(Expense._fields[f]._description_selection(self.env)) for f in ('state', 'payment_mode')}
        for row in result['rows']:
            for f in ('state', 'payment_mode'):
                row[f] = labels[f].get(row[f], row[f] or '')
        # show Untaxed before Tax and Total
        columns = result['columns']
        untaxed = next(c for c in columns if c['key'] == 'untaxed')
        columns.remove(untaxed)
        columns.insert(next(i for i, c in enumerate(columns) if c['key'] == 'tax_amount'), untaxed)
        result['notes'] = [self.expense_note()]
        return result


@register
class EmployeeExpenseAnalysis(ExpenseMixin, HRGrouped):
    key = 'hr_employee_wise_expense_analysis'
    title = _lt("Employee-wise Expense Analysis")
    filters = ('period', 'company', 'branch', 'department', 'employee', 'dimension', 'approval')
    dimensions = {
        'employee': ('employee_id', _lt("Employee")),
        'department': ('department_id', _lt("Department")),
        'category': ('product_id', _lt("Expense Category")),
        'payment_mode': ('payment_mode', _lt("Paid By")),
        'month': ('date:month', _lt("Month")),
    }
    sort_key = 'total'
    empty_label = _lt("None")

    def get_measures(self):
        return [
            M('count', _lt("Expenses"), '__count', 'integer', kpi=True),
            M('employees', _lt("Employees"), 'employee_id:count_distinct', 'integer', total=False),
            M('untaxed', _lt("Untaxed"), derive=lambda v: (v.get('total') or 0.0) - (v.get('tax') or 0.0)),
            M('tax', _lt("Tax"), 'tax_amount:sum_currency'),
            M('total', _lt("Total"), 'total_amount:sum_currency', kpi=True, higher_is_better=False),
            M('avg', _lt("Avg. Expense"), derive=lambda v: ratio(v.get('total'), v.get('count'))),
        ]

    def get_notes(self):
        return [self.expense_note()]
