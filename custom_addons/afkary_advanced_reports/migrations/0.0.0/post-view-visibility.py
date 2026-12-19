""" Remove the temporary default set by pre-view-visibility.py (only if it was set by it). """


def migrate(cr, version):
    cr.execute("SELECT to_regclass('pg_temp.afk_view_visibility_default')")
    if cr.fetchone()[0]:
        cr.execute("ALTER TABLE ir_ui_view ALTER COLUMN visibility DROP DEFAULT")
        cr.execute("DROP TABLE pg_temp.afk_view_visibility_default")
