{
    'name': 'Lamp Login',
    'summary': 'Cinematic "pull the lamp cord" login screen on top of the standard Odoo login',
    'description': """
Replaces the visual layer of the /web/login page with a dark room and a hanging
lamp whose pull cord signs the user in. Authentication, sessions, CSRF and
validation are untouched: the cord submits the original Odoo login form to the
original /web/login controller.
    """,
    'version': '20.0.1.0.0',
    'category': 'Hidden/Tools',
    'license': 'LGPL-3',
    'author': 'Custom',
    'depends': ['web'],
    'data': [
        'views/login_templates.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'lamp_login/static/src/scss/lamp_login.scss',
            'lamp_login/static/src/js/lamp_login.js',
        ],
    },
    'installable': True,
    'application': False,
}
