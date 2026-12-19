from . import services
from . import models
from . import controllers


def _uninstall_hook(env):
    """ Drop the indexes this module added to other applications' tables (Odoo removes its own tables). """
    from odoo.tools.sql import SQL
    for name, _table, _columns in env['afkary.report.engine']._EXTRA_INDEXES:
        env.cr.execute(SQL("DROP INDEX IF EXISTS %s", SQL.identifier(name)))
