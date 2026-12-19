{
    'name': 'POS Modern',
    'summary': 'Modern premium redesign of the Point of Sale interface (Afkary Expo)',
    'description': """
Restyles the Odoo Point of Sale product screen: dark navy header, category
sidebar, modern product cards with price / stock / favourite, and a redesigned
cart panel. Purely a UI layer: every action goes through standard POS logic.
""",
    'version': '20.0.1.0.0',
    'category': 'Sales/Point of Sale',
    'license': 'LGPL-3',
    'author': 'Afkary Expo',
    'depends': ['point_of_sale', 'pos_stock'],
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_modern/static/src/scss/_variables.scss',
            'pos_modern/static/src/scss/**/*.scss',
            'pos_modern/static/src/store/**/*',
            'pos_modern/static/src/components/**/*',
            'pos_modern/static/src/screens/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
