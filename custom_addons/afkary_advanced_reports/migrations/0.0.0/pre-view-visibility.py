""" Odoo 20 workaround, run at every version upgrade of this module (bump the version when adding views).

When the Website app is installed, ir_ui_view.visibility is NOT NULL without a
database default. During an upgrade this module loads before Website, so the
ORM does not know that column yet and cannot insert any *new* view (new
report templates, list or form views). A temporary database default lets
those inserts succeed; post-view-visibility.py removes it right after this
module's data is loaded. Nothing is changed when Website is not installed.
"""


def migrate(cr, version):
    cr.execute("""
        SELECT 1 FROM information_schema.columns
         WHERE table_name = 'ir_ui_view' AND column_name = 'visibility' AND column_default IS NULL
    """)
    if cr.fetchone():
        cr.execute("ALTER TABLE ir_ui_view ALTER COLUMN visibility SET DEFAULT 'public'")
        cr.execute("CREATE TEMP TABLE IF NOT EXISTS afk_view_visibility_default (dummy int)")
