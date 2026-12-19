# Odoo 20 – Afkary Expo (معرض أفكاري)

Custom Odoo 20 Community modules and tooling for Afkary Expo.

## Layout
- `custom_addons/` – installed custom modules (Afkary website, POS, reports, AI search, MuK theme modules, …)
- `staging_addons/` – modules under development
- `scripts/` – website setup / data scripts
- `docs/` – module documentation and screenshots

## Not in this repo
- `odoo/` – Odoo 20 source: clone from https://github.com/odoo/odoo
- `venv/` – Python 3.12 virtualenv: `python3 -m venv venv && venv/bin/pip install -r odoo/requirements.txt`
- `ai_models/` – local CLIP model for visual search (see `docs/visual-search/README.md`)
- `odoo.conf` – copy `odoo.conf.example` to `odoo.conf` and set `admin_passwd`

## Run / upgrade a module
```bash
source venv/bin/activate
python odoo/odoo-bin -c odoo.conf -d testdb -u MODULE_NAME --stop-after-init --http-port=8070
```
