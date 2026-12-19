from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestExecutiveLauncher(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_a = new_test_user(cls.env, login='lux_a', groups='base.group_user', name='Alice Launcher')
        cls.user_b = new_test_user(cls.env, login='lux_b', groups='base.group_user', name='Bob Launcher')
        cls.admin = new_test_user(cls.env, login='lux_admin', groups='base.group_user,base.group_system')
        cls.settings_menu = cls.env.ref('base.menu_administration')
        # any application the plain internal user can open (depends on installed modules)
        cls.app_menu = cls.env['ir.ui.menu'].with_user(cls.user_a).get_user_roots()[:1].sudo()
        cls.Pref = cls.env['lux.launcher.app.pref']

    def setUp(self):
        super().setUp()
        if not self.app_menu:
            self.skipTest("No application visible to a plain internal user")

    def test_data_respects_menu_visibility(self):
        data_user = self.env['lux.launcher'].with_user(self.user_a).get_launcher_data()
        data_admin = self.env['lux.launcher'].with_user(self.admin).get_launcher_data()
        self.assertIn(self.app_menu.id, data_user['apps'])
        self.assertNotIn(self.settings_menu.id, data_user['apps'],
                         "A regular user must not receive metadata for the Settings app")
        self.assertIn(self.settings_menu.id, data_admin['apps'])
        self.assertEqual(data_admin['apps'][self.settings_menu.id]['department'], 'admin')
        self.assertEqual(data_user['profile']['name'], 'Alice Launcher')
        for key in ('activities', 'pending', 'notifications', 'updates', 'preferences', 'activity_counts'):
            self.assertIn(key, data_user)

    def test_favorites_and_visits(self):
        Pref = self.Pref.with_user(self.user_a)
        prefs = Pref.lux_toggle_favorite(self.app_menu.id)
        self.assertEqual(prefs['favorites'], [self.app_menu.id])
        Pref.lux_track_visit(self.app_menu.id)
        Pref.lux_track_visit(self.app_menu.id)
        prefs = Pref.lux_get_preferences()
        self.assertEqual(prefs['recent'], [self.app_menu.id])
        self.assertEqual(prefs['frequent'], [{'id': self.app_menu.id, 'count': 2}])
        prefs = Pref.lux_toggle_favorite(self.app_menu.id)
        self.assertEqual(prefs['favorites'], [])
        prefs = Pref.lux_clear_recent()
        self.assertEqual(prefs['recent'], [])

    def test_cannot_store_invisible_app(self):
        Pref = self.Pref.with_user(self.user_a)
        prefs = Pref.lux_toggle_favorite(self.settings_menu.id)
        self.assertEqual(prefs['favorites'], [])
        Pref.lux_track_visit(self.settings_menu.id)
        self.assertFalse(self.Pref.sudo().search([('user_id', '=', self.user_a.id)]))

    def test_preferences_are_private(self):
        self.Pref.with_user(self.user_a).lux_toggle_favorite(self.app_menu.id)
        self.assertFalse(self.Pref.with_user(self.user_b).search([]),
                         "Users must not see each other's launcher preferences")
        self.assertEqual(self.Pref.with_user(self.user_b).lux_get_preferences()['favorites'], [])

    def test_client_action(self):
        action = self.env.ref('lux_executive_launcher.action_executive_launcher')
        self.assertEqual(action.tag, 'lux_executive_launcher.launcher')
        self.assertEqual(action.path, 'launcher')
