""" From 20.0.1.2.0 report definitions and categories are loaded with noupdate="1": the
report permissions, titles and order an administrator sets are kept across upgrades.
The flag only applies to new records by itself, so set it on the existing ones too.
Runs after this version's data was loaded once more (names and groups are current). """


def migrate(cr, version):
    cr.execute("""
        UPDATE ir_model_data SET noupdate = TRUE
         WHERE module = 'afkary_advanced_reports'
           AND model IN ('afkary.report.definition', 'afkary.report.category')
    """)
