{
    'name': 'Executive App Launcher',
    'summary': 'Luxury black & champagne-gold application launcher for the Odoo backend',
    'description': """
Executive App Launcher
======================

Replaces the backend "Home Menu" with a premium, fullscreen application launcher
that matches the black / dark-brown / champagne-gold login theme.

* Applications are read from the live menu service, so installed apps, groups,
  access rights and multi-company are respected exactly as in standard Odoo.
* Opening an application uses the original menu and window action.
* Favourites, recent and frequent apps are stored per user in a dedicated
  model protected by a record rule.
* The information panel only reads data through the ORM with the current
  user's rights (no sudo on business data).
* The top bar renders Odoo's own systray items (messages, activities, company
  switcher, user menu), so their behaviour is unchanged.
    """,
    'version': '20.0.1.0.0',
    'category': 'Themes/Backend',
    'license': 'LGPL-3',
    'author': 'Custom',
    'depends': ['web', 'mail', 'muk_web_theme'],
    'data': [
        'security/ir.access.csv',
        'data/lux_launcher_action.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'lux_executive_launcher/static/src/launcher/**/*',
            'lux_executive_launcher/static/src/webclient/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
