# Simplify Access Management: Odoo 20 migration notes

Technical name: `pc_simplify_access_management`. Version `20.0.2.0.3`, migrated from `19.0.2.0.3`.

The app name, the menu ("Access Studio"), the screens, the tabs, the buttons and the
help texts are unchanged. Only the parts that do not work on Odoo 20 were changed.

## Installation

1. Copy (or unzip) the folder `pc_simplify_access_management` into your Odoo 20
   addons path, for example `~/odoo20/custom_addons/`.
   Note: Odoo's *Apps > Import Module* (ZIP upload) only accepts data-only modules,
   and this module contains Python code, so the folder has to go into the addons path.
2. The module `pc_advanced_web_domain_widget` is **not** needed any more. Do not copy it:
   it is an Odoo 19 module and would not install on Odoo 20.
3. Restart Odoo, then go to *Apps > Update Apps List*, search "Simplify Access Management"
   and click *Activate*. Command-line equivalent:

       python odoo-bin -c odoo.conf -d <db> -i pc_simplify_access_management --stop-after-init

   Upgrade after replacing the files:

       python odoo-bin -c odoo.conf -d <db> -u pc_simplify_access_management --stop-after-init

4. As on Odoo 19, the "Access Studio" menu and the "Access Management" tab on users are
   only visible to members of the **Access Management** group. Install does not give
   that group to anyone. Add it to your administrator (Settings > Users > the user >
   Access Rights; groups without an application are listed in developer mode).

## Automated tests

    python odoo-bin -c odoo.conf -d <db> -u pc_simplify_access_management \
        --test-tags /pc_simplify_access_management --stop-after-init

The 21 tests are in `tests/test_access_management.py`. They create their own users and
data and roll everything back. They cover:

- read-only users and the admin protection;
- record filters, the `0` placeholder and `date_filter`;
- the rule that Access Management can never grant more than Odoo;
- invalid filters (refused, not ignored);
- company-specific rules and faked companies;
- per-user menus, fields, views, import/export and chatter;
- direct JSON-RPC calls;
- disabled login, hidden view types and the export field list.

## What changed and why

| Area | Odoo 19 | Odoo 20 |
|---|---|---|
| ACL file | `security/ir.model.access.csv` | `security/ir.access.csv`. `ir.model.access` and `ir.rule` were removed in Odoo 20 and replaced by `ir.access`. The same groups get the same rights. |
| Read-only and Domain Access enforcement | Overrides of `ir.model.access.check` (`models/ir_model_access.py`) and `ir.rule._compute_domain` (`models/ir_rule.py`) | These models no longer exist. Both files were replaced by `models/access_enforcement.py`, which hooks `_access_domain`. Odoo 20 uses that single method for every access check: model access, record rules, search, read, write, create, unlink, export and RPC. |
| create/write/unlink checks in `models/models.py` | Done in Python before the write | Moved to `access_enforcement.py`. The "Due to access management rule…" message is kept, and is now also shown when Odoo itself detects the refusal. |
| Domain helpers | Imported from `pc_advanced_web_domain_widget` | Bundled in `models/domain_prepare.py`, so the dependency was removed. |
| Filter editor (Domain Access tab) | `terabits_domain` widget | Odoo's standard `domain` widget. |
| Cache clearing | `registry.clear_cache()` / `clear_all_caches()` | These no longer exist. The module now clears the access, menu and view caches when a rule, a rule line or a user's rules change. It also no longer clears all caches on every page load. |
| Per-user view cache | Hidden fields and buttons, chatter, create/edit/delete flags | Odoo 20 caches views without the user in the key, so the user and company were added to the key. One user's restrictions are never served to another user. |
| Menu hiding | `ir.ui.menu.search_fetch` | Kept. Also applied after Odoo 20's group-based menu cache, so it no longer leaks to users with the same groups. Works without an HTTP request. A `cids` cookie for a company the user does not belong to is ignored. |
| `/web/action/load` | Parameter `additional_context` | Parameter renamed to `context` (Odoo 20 signature). |
| Tab and settings translations | `Field.get_translation_dictionary` | `StoredTranslations._get_translation_dictionary` |
| `_postprocess_tag_filter/a/div` | Called the wrong parent method (`_postprocess_tag_page`) | Each one calls its own parent method. On Odoo 20 the old code crashed every search view. |
| JavaScript (Owl 3) | `useState`, `this.render()`, `@mail/chatter/web_portal/chatter`, bare template names | `proxy`, `render(this)`, `@mail/chatter/web_portal_project/chatter`, `this.` prefixes in templates |
| Chatter buttons | `t-if` on the buttons | Kept. A CSS class on the chatter toolbar was added (`static/src/scss/hide_chatter.scss`), so the buttons stay hidden when a theme such as `muk_web_chatter` replaces them. |
| `ir.config_parameter.get_param` | | Renamed `get_str` in Odoo 20 |

### Bugs of the Odoo 19 version fixed (approved)

- Record filters of Domain Access were never applied:
  - `ir_rule.py` checked the module name `simplify_access_management`;
  - it used `prepare_domain_v2` without importing it.
- The "Access Management" tab of the user form referenced the group
  `simplify_access_management.group_access_management_bits`. It now references the
  group of this module.

### Small fixes needed for Odoo 20

- The uninstall check also used the wrong module name. During uninstall the rules
  are now disabled as intended.
- The export field list removed hidden fields while looping over the same list, so
  some hidden fields could be skipped.
- `res.users.create` checked the empty recordset `self` instead of the created users,
  so the read-only admin protection did not run on user creation.

## Behaviour changes to be aware of

1. **Rules only restrict (agreed).** On Odoo 19, a Domain Access line could *grant* a
   model right that the user's groups did not give. On Odoo 20 the result is always
   "what Odoo allows" AND "what the rule allows". A rule can never give more access
   than the user's groups, ACLs and record rules.
2. Read-only is now enforced:
   - for rules with **Apply Without Company**, not only company-linked rules;
   - for every request, not only HTTP requests.

   The Odoo 19 code skipped these cases silently, even though the screens already
   showed the user as read-only.
3. Unchecking **Read** on a Domain Access line still shows empty lists, as on Odoo 19.
   The rule only removes the user's own right; `sudo()` and system work are not
   affected.
4. A filter that can no longer be evaluated (for example, it references a deleted
   field) now matches no record, and the error is logged. It is no longer silently
   ignored.

## Not migrated as-is

- The custom date choices of the old `terabits_domain` editor ("Today", "This month",
  … through the `date_filter` operator) are not offered by Odoo 20's standard editor.
  **Filters already saved with them still work**: they are evaluated by the bundled
  `prepare_domain_v2`. New date filters can use the standard editor's date conditions.
- `BaseModel.load_views()` no longer exists in Odoo 20, so its override was removed.
  Hiding view types still works through `/web/action/load` and `/web/action/run`
  (tested).

## Known limitations (unchanged from Odoo 19)

- **Field Access** (invisible / read-only / required) and **Button/Tab Access** change
  the views, the export field list and the field pickers. They are not record-level
  security: a technical user calling the API directly can still read a hidden field.
  Use Odoo field groups if a field must be protected at the data level.
- Hiding settings blocks (`res.config.settings`) targets `<app>` nodes from a `div`
  hook and was not re-tested.
