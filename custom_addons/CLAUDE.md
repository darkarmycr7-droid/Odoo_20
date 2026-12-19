# Project rules
- This is Odoo 20 Community, Python 3.12, PostgreSQL 16, running in WSL Ubuntu.
- Odoo source: ~/odoo20/odoo (NEVER edit files there; read it for reference only).
- All custom modules go in ~/odoo20/custom_addons, one folder per module.
- Follow Odoo 20 coding guidelines; use _inherit to extend models and xpath to extend views.
- Always include security/ir.model.access.csv for new models.
- Database for testing: testdb. Config: ~/odoo20/odoo.conf
- To install/upgrade a module and check for errors:
  cd ~/odoo20 && source venv/bin/activate && python odoo/odoo-bin -c odoo.conf -d testdb -u MODULE_NAME --stop-after-init --http-port=8070
