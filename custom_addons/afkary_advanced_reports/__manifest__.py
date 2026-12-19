{
    'name': 'Afkary Expo - Advanced Reporting & Analytics',
    'summary': 'Central reporting dashboard and report catalog for Afkary Expo management',
    'description': """
One Reporting & Analytics application: KPI dashboard, a catalog of business
reports grouped by category, common filters, drill-down to Odoo records.

Every figure is read through the Odoo ORM as the current user, so access
rights, record rules and multi-company restrictions always apply. Reports
for applications that are not installed are hidden automatically.

Reports export to Excel and PDF, configurations can be saved (own or shared),
and reports can be emailed on a schedule to authorised users, each recipient
receiving the figures their own access rights allow.
""",
    'version': '20.0.1.2.0',
    'category': 'Productivity/Reporting',
    'license': 'LGPL-3',
    'author': 'Afkary Expo',
    # Only the framework is required: business apps (sale, point_of_sale,
    # stock, purchase, account, hr...) are detected at runtime.
    'depends': ['base', 'web', 'mail'],
    'data': [
        'security/groups.xml',
        'security/ir.access.csv',
        'data/report_category_data.xml',
        'data/report_definition_data.xml',
        'data/cron.xml',
        'report/report_pdf.xml',
        'views/report_definition_views.xml',
        'views/report_schedule_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'afkary_advanced_reports/static/src/scss/*.scss',
            'afkary_advanced_reports/static/src/utils/**/*',
            'afkary_advanced_reports/static/src/components/**/*',
            'afkary_advanced_reports/static/src/report_hub/**/*',
            'afkary_advanced_reports/static/src/report_view/**/*',
        ],
        'web.report_assets_common': [
            'afkary_advanced_reports/static/src/pdf/report_pdf.scss',
        ],
    },
    'uninstall_hook': '_uninstall_hook',
    'installable': True,
    'application': True,
}
