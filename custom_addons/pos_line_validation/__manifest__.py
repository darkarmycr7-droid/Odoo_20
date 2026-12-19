{
    'name': 'POS Line Validation',
    'summary': 'Block POS order validation when a line has 0 quantity or 0 price',
    'version': '20.0.1.0.0',
    'category': 'Sales/Point of Sale',
    'license': 'LGPL-3',
    'author': 'Cyber',
    'depends': ['point_of_sale'],
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_line_validation/static/src/app/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
