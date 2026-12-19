# -*- coding: utf-8 -*-
# Copyright © 2024 Pro Comrades (http://www.procomrades.com)
# @author: Pro Comrades (info@procomrades.com)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html).

{
    'name': 'Simplify Access Management',
    'version': '20.0.2.0.3',
    'sequence': 5,
    'author': 'Pro Comrades',
    'website': 'http://www.procomrades.com',
    'support': 'info@procomrades.com',
    'license': 'AGPL-3',
    'category': 'Services',
    'summary': 'All In One Access Management App for setting access rights for fields, models, menus, views.',
    'description': """
Simplify Access Management
==========================
All In One Access Management App for setting the correct access rights for fields, models, menus, views for any module and for any user.

Features:
---------
* Model/App access (Reports, Actions, Views, Readonly, Create, Write, Delete, Export, Archive)
* Fields access (Invisible, Readonly fields for any model/app)
* Menu access (Hide any menu/submenu for selected users)
* Views Access (Hide Tree, Form, Kanban, Calendar, Pivot & Graph views)
* Hide Tabs and buttons
* Make any user Readonly
* User-wise access management
* Multi Company supported
""",
    "images": ["static/description/banner.gif"],
    "price": 343,
    "currency": "EUR",
    'data': [
        'security/res_groups.xml',
        'security/ir.access.csv',
        'data/view_data.xml',
        'views/access_management_view.xml',
        'views/res_users_view.xml',
        'views/store_model_nodes_view.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'pc_simplify_access_management/static/src/js/action_menus.js',
            'pc_simplify_access_management/static/src/js/hide_chatter.js',
            'pc_simplify_access_management/static/src/js/cog_menu.js',
            'pc_simplify_access_management/static/src/js/list_spreadsheet.js',
            'pc_simplify_access_management/static/src/js/form_controller.js',
            'pc_simplify_access_management/static/src/xml/mailChatter.xml',
            'pc_simplify_access_management/static/src/scss/hide_chatter.scss',
            'pc_simplify_access_management/static/src/js/model_field_selector.js',
            'pc_simplify_access_management/static/src/js/search_bar_menu.js',
            'pc_simplify_access_management/static/src/js/custom_group_by_item.js',
            'pc_simplify_access_management/static/src/xml/custom_group_by_item.xml',
        ],
    },
    # Odoo 20: 'pc_advanced_web_domain_widget' (Odoo 19 only) is no longer required.
    # Its two server-side helpers are bundled in models/domain_prepare.py and the
    # Domain Access filter uses Odoo's standard domain editor.
    'depends': ['base', 'mail', 'web'],
    'post_init_hook': 'post_install_action_dup_hook',
    'installable': True,
    'auto_install': False,
    'application': True,
    'web_icon': 'pc_simplify_access_management/static/description/icon.png',
}
