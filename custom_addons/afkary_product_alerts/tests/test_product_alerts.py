from datetime import timedelta
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

from odoo.addons.website_sale.tests.common import MockRequest

P = "afkary_product_alerts."


@tagged("post_install", "-at_install", "afkary_product_alerts")
class ProductAlertsCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        env = cls.env
        # pricelists on, like the shop
        env.ref("base.group_user").write({"implied_ids": [(4, env.ref("product.group_product_pricelist").id)]})
        ICP = env["ir.config_parameter"].sudo()
        for key, value in {
            "price_drop_enabled": True, "back_in_stock_enabled": True, "email_enabled": True,
            "website_enabled": True, "whatsapp_enabled": False, "digest_enabled": True,
            "guest_confirmation": True,
        }.items():
            ICP.set_bool(P + key, value)
        for key, value in {"cooldown_hours": 0, "daily_limit": 0, "retry_max": 3,
                           "rate_limit_per_hour": 100, "max_alerts_per_subscriber": 100}.items():
            ICP.set_int(P + key, value)
        ICP.set_float(P + "min_drop_percent", 0.0)

        cls.company = env.company
        cls.currency = cls.company.currency_id
        cls.warehouse = env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        cls.website = env["website"].create({
            "name": "Alerts Test Shop", "company_id": cls.company.id, "warehouse_id": cls.warehouse.id,
        })
        cls.pricelist = env["product.pricelist"].create({
            "name": "Alerts Test Prices", "currency_id": cls.currency.id, "website_id": cls.website.id,
            "selectable": True, "company_id": cls.company.id, "sequence": 1,
        })
        cls.notebook = env["product.template"].create({
            "name": "Blue Notebook", "list_price": 5.0, "is_published": True, "sale_ok": True,
            "type": "consu", "is_storable": True, "allow_out_of_stock_order": False,
            "taxes_id": [(6, 0, [])], "company_id": cls.company.id,
        })
        cls.notebook_variant = cls.notebook.product_variant_id
        # a product with two colours, the red one costs more
        cls.color = env["product.attribute"].create({
            "name": "Alert Colour", "create_variant": "always",
            "value_ids": [(0, 0, {"name": "Blue"}), (0, 0, {"name": "Red"})],
        })
        cls.vase = env["product.template"].create({
            "name": "Ribbed Vase", "list_price": 10.0, "is_published": True, "sale_ok": True,
            "type": "consu", "is_storable": True, "allow_out_of_stock_order": False,
            "taxes_id": [(6, 0, [])], "company_id": cls.company.id,
            "attribute_line_ids": [(0, 0, {"attribute_id": cls.color.id,
                                           "value_ids": [(6, 0, cls.color.value_ids.ids)]})],
        })
        ptavs = cls.vase.attribute_line_ids.product_template_value_ids
        ptavs.filtered(lambda v: v.name == "Red").price_extra = 2.0
        cls.vase_blue = cls.vase.product_variant_ids.filtered(
            lambda p: p.product_template_attribute_value_ids.name == "Blue")
        cls.vase_red = cls.vase.product_variant_ids - cls.vase_blue

        cls.alice = env["res.partner"].create({"name": "Alice", "email": "alice@example.com", "lang": "en_US"})
        cls.bob = env["res.partner"].create({"name": "Bob", "email": "bob@example.com", "lang": "en_US"})
        cls.Alert = env["afkary.product.alert"]
        cls.Notification = env["afkary.product.alert.notification"]

    def setUp(self):
        super().setUp()
        # only look at emails made by the test, not mails already queued in the database
        self.first_mail_id = (self.env["mail.mail"].search([], order="id desc", limit=1).id or 0) + 1

    # helpers ------------------------------------------------------------

    def subscribe(self, partner, record, alert_type="price_drop", **kw):
        template = record.product_tmpl_id if record._name == "product.product" else record
        variant = record if record._name == "product.product" else None
        return self.Alert._subscribe(
            self.website, template, variant, alert_type=alert_type, partner=partner,
            pricelist=self.pricelist, **kw)

    def run_engine(self):
        self.Alert._cron_check_alerts()

    def notifications(self, alerts, channel="email"):
        return self.Notification.search([("alert_id", "in", alerts.ids), ("channel", "=", channel)])

    def set_stock(self, product, qty, location=None):
        self.env["stock.quant"].with_context(inventory_mode=True).create({
            "product_id": product.id,
            "location_id": (location or self.warehouse.lot_stock_id).id,
            "inventory_quantity": qty,
        }).action_apply_inventory()

    def deliver_emails(self, fail=False):
        """Run the sending cron, then the mail queue against a fake SMTP server
        (Odoo skips sending during tests). `fail`: the server refuses connections."""
        self.Notification._cron_send_notifications()
        mails = self.env["mail.mail"].search([("state", "=", "outgoing"), ("id", ">=", self.first_mail_id)])
        IrMailServer = type(self.env["ir.mail_server"])
        connect = (patch.object(IrMailServer, "_connect__", side_effect=ConnectionRefusedError("SMTP down"))
                   if fail else patch.object(IrMailServer, "_connect__", return_value=MagicMock()))
        with patch.object(IrMailServer, "_disable_send", return_value=False), connect, \
                patch.object(IrMailServer, "send_email", return_value="<alert-test@example.com>"):
            mails.send()
        return mails


@tagged("post_install", "-at_install", "afkary_product_alerts")
class TestPricing(ProductAlertsCommon):

    def test_price_matches_website_combination_info(self):
        """The engine price is exactly the price the product page shows (pricelist, variant)."""
        self.env["product.pricelist.item"].create({
            "pricelist_id": self.pricelist.id, "applied_on": "1_product", "product_tmpl_id": self.vase.id,
            "compute_price": "discount", "price_discount": 20,
        })
        Pricing = self.env["afkary.product.alert.pricing"]
        fpos = self.env["account.fiscal.position"]
        snaps = Pricing._get_snapshots(self.website, self.pricelist, fpos, self.vase.product_variant_ids)
        with MockRequest(self.env, website=self.website, website_sale_current_pl=self.pricelist.id):
            for variant in self.vase.product_variant_ids:
                info = self.vase.with_context(website_id=self.website.id)._get_combination_info(
                    product_id=variant.id, pricelist=self.pricelist, fiscal_position=fpos)
                self.assertAlmostEqual(snaps[variant.id]["price"], info["price"], places=3,
                                       msg=variant.display_name)
        self.assertAlmostEqual(snaps[self.vase_blue.id]["price"], 8.0)
        self.assertAlmostEqual(snaps[self.vase_red.id]["price"], 9.6)

    def test_customer_specific_pricelist(self):
        """A customer with their own pricelist is compared with their own price."""
        vip = self.env["product.pricelist"].create({
            "name": "VIP", "currency_id": self.currency.id, "website_id": self.website.id,
            "selectable": False, "company_id": self.company.id,
            "item_ids": [(0, 0, {"applied_on": "3_global", "compute_price": "discount", "price_discount": 10})],
        })
        self.alice.specific_property_product_pricelist = vip
        alert = self.subscribe(self.alice, self.notebook_variant)
        self.assertEqual(alert.subscription_price, 4.5)
        self.assertEqual(alert.pricelist_id, vip)

    def test_availability_rules(self):
        Pricing = self.env["afkary.product.alert.pricing"]

        def snap():
            return Pricing._get_snapshots(self.website, self.pricelist, self.env["account.fiscal.position"],
                                          self.notebook_variant)[self.notebook_variant.id]
        self.assertFalse(snap()["available"])
        self.set_stock(self.notebook_variant, 3)
        self.assertTrue(snap()["available"])
        self.notebook.is_published = False
        self.assertFalse(snap()["sellable"])
        self.assertFalse(snap()["available"])


@tagged("post_install", "-at_install", "afkary_product_alerts")
class TestScenarios(ProductAlertsCommon):

    def test_01_price_drop_sends_exactly_one_notification(self):
        alert = self.subscribe(self.alice, self.notebook_variant)
        self.assertEqual(alert.subscription_price, 5.0)
        self.notebook.list_price = 4.0
        self.assertTrue(alert.needs_check, "a price write flags the alert")
        self.run_engine()
        self.run_engine()  # a second run must not notify again
        emails = self.notifications(alert)
        self.assertEqual(len(emails), 1)
        self.assertEqual(emails.kind, "price_drop")
        self.assertEqual((emails.old_price, emails.new_price), (5.0, 4.0))
        self.assertFalse(self.notifications(alert, "website"), "no account: no website bell")
        mails = self.deliver_emails()
        self.assertEqual(len(mails), 1)
        self.assertEqual(emails.state, "sent")
        self.assertIn("Blue Notebook", mails.body_html)
        self.assertIn("4.00", mails.body_html)
        self.assertIn(emails.access_token, mails.body_html, "Shop Now link is tracked")
        self.assertEqual(mails.subject, "Price Drop Alert! Your Favourite Product Is Now Cheaper")

    def test_02_target_price_reached(self):
        alert = self.subscribe(self.alice, self.notebook_variant, target_price=3.5)
        self.notebook.list_price = 4.0  # lower, but not the target
        self.run_engine()
        self.assertFalse(self.notifications(alert))
        # pricelist promotion brings the website price to the target
        self.env["product.pricelist.item"].create({
            "pricelist_id": self.pricelist.id, "applied_on": "1_product",
            "product_tmpl_id": self.notebook.id, "compute_price": "fixed", "fixed_price": 3.5,
        })
        self.run_engine()
        notif = self.notifications(alert)
        self.assertEqual(notif.kind, "target_reached")
        self.assertEqual((notif.target_price, notif.new_price), (3.5, 3.5))
        self.assertTrue(alert.target_reached)
        mails = self.deliver_emails()
        self.assertEqual(mails.subject, "Your Target Price Has Been Reached!")

    def test_02b_target_must_be_below_current_price(self):
        with self.assertRaises(UserError):
            self.subscribe(self.alice, self.notebook_variant, target_price=6.0)

    def test_03_back_in_stock(self):
        alert = self.subscribe(self.alice, self.notebook_variant, alert_type="back_in_stock")
        self.assertFalse(alert.is_available)
        self.set_stock(self.notebook_variant, 5)
        self.assertTrue(alert.needs_check, "a done stock move flags the alert")
        self.run_engine()
        notif = self.notifications(alert)
        self.assertEqual(notif.kind, "back_in_stock")
        self.assertEqual(alert.state, "done")
        mails = self.deliver_emails()
        self.assertEqual(mails.subject, "Good News! Your Favourite Product Is Back in Stock")
        self.assertIn("SHOP NOW", mails.body_html)
        self.assertIn("/web/image/product.template/%s/image_512" % self.notebook.id, mails.body_html)

    def test_03b_cannot_wait_for_an_available_product(self):
        self.set_stock(self.notebook_variant, 2)
        with self.assertRaises(UserError):
            self.subscribe(self.alice, self.notebook_variant, alert_type="back_in_stock")

    def test_04_unsubscribe_stops_everything(self):
        alert = self.subscribe(self.alice, self.notebook_variant)
        self.notebook.list_price = 4.0
        self.run_engine()
        notif = self.notifications(alert)
        alert.action_unsubscribe()  # before the email left
        self.assertEqual(notif.state, "cancelled")
        self.notebook.list_price = 3.0
        self.run_engine()
        self.assertEqual(len(self.notifications(alert)), 1)
        self.assertFalse(self.deliver_emails())

    def test_05_each_customer_gets_their_own(self):
        a1 = self.subscribe(self.alice, self.notebook_variant)
        a2 = self.subscribe(self.bob, self.notebook_variant)
        guest = self.Alert._subscribe(self.website, self.notebook, self.notebook_variant,
                                      alert_type="price_drop", email="carol@example.com",
                                      pricelist=self.pricelist, confirmed=False)
        self.assertEqual(guest.state, "pending", "guests confirm their email first")
        guest.action_confirm()
        self.notebook.list_price = 4.5
        self.run_engine()
        for alert in a1 | a2 | guest:
            self.assertEqual(len(self.notifications(alert)), 1)
        self.assertEqual(set(self.notifications(a1 | a2 | guest).mapped("email")),
                         {"alice@example.com", "bob@example.com", "carol@example.com"})
        self.assertFalse(self.notifications(guest, "website"), "guests have no website bell")

    def test_06_price_increase_sends_nothing(self):
        alert = self.subscribe(self.alice, self.notebook_variant)
        self.notebook.list_price = 7.0
        self.run_engine()
        self.assertFalse(self.notifications(alert))
        self.assertEqual(alert.current_price, 7.0)
        # back to 5: still not below what the customer saw when subscribing
        self.notebook.list_price = 5.0
        self.run_engine()
        self.assertFalse(self.notifications(alert))

    def test_07_in_stock_but_not_sellable_online(self):
        alert = self.subscribe(self.alice, self.notebook_variant, alert_type="back_in_stock")
        self.notebook.is_published = False
        self.set_stock(self.notebook_variant, 5)
        self.run_engine()
        self.assertFalse(self.notifications(alert))
        self.assertEqual(alert.state, "active")
        # stock in another warehouse than the website's does not count either
        self.notebook.is_published = True
        self.env["stock.quant"].search([("product_id", "=", self.notebook_variant.id)]).with_context(
            inventory_mode=True).write({"inventory_quantity": 0})
        self.env["stock.quant"].search([("product_id", "=", self.notebook_variant.id)]).action_apply_inventory()
        other = self.env["stock.warehouse"].create({"name": "Other WH", "code": "OTWH", "company_id": self.company.id})
        self.set_stock(self.notebook_variant, 5, location=other.lot_stock_id)
        self.run_engine()
        self.assertFalse(self.notifications(alert))
        # finally in the website warehouse
        self.set_stock(self.notebook_variant, 5)
        self.run_engine()
        self.assertEqual(len(self.notifications(alert)), 1)

    def test_08_email_failure_retries_without_duplicates(self):
        alert = self.subscribe(self.alice, self.notebook_variant)
        self.notebook.list_price = 4.0
        self.run_engine()
        notif = self.notifications(alert)
        self.deliver_emails(fail=True)
        self.assertEqual(notif.state, "pending", "temporary failure: retried later")
        self.assertEqual(notif.attempt_count, 1)
        self.assertTrue(notif.error_message)
        self.assertGreater(notif.next_attempt_date, fields.Datetime.now())
        first_mail = notif.mail_id
        self.assertEqual(first_mail.state, "exception")
        # nothing is resent before the retry time
        self.Notification._cron_send_notifications()
        self.assertEqual(first_mail.state, "exception")
        # retry time reached: the same email goes out again
        notif.next_attempt_date = fields.Datetime.now() - timedelta(minutes=1)
        self.deliver_emails()
        self.assertEqual(notif.state, "sent")
        self.assertEqual(notif.mail_id, first_mail, "the same mail.mail is retried")
        self.assertEqual(self.env["mail.mail"].search_count([("id", "=", first_mail.id)]), 1)
        self.assertEqual(len(self.notifications(alert)), 1)
        self.assertEqual(notif.attempt_count, 2)

    def test_08b_permanent_failure_and_max_attempts(self):
        alert = self.subscribe(self.alice, self.notebook_variant)
        self.notebook.list_price = 4.0
        self.run_engine()
        notif = self.notifications(alert)
        for _i in range(3):
            notif.next_attempt_date = fields.Datetime.now() - timedelta(minutes=1)
            self.deliver_emails(fail=True)
        self.assertEqual(notif.state, "failed")
        self.assertEqual(notif.attempt_count, 3)

    def test_08c_duplicate_event_is_rejected(self):
        alert = self.subscribe(self.alice, self.notebook_variant)
        snap = alert._snapshot()
        settings = self.Alert._afk_settings()
        alert._create_notifications("price_drop", snap, settings)
        alert.event_count -= 1  # simulate two processes evaluating the same event
        with mute_logger("odoo.sql_db"):
            created = alert._create_notifications("price_drop", snap, settings)
        self.assertEqual(created, 0)
        self.assertEqual(len(self.notifications(alert)), 1)

    def test_09_variant_specific(self):
        blue = self.subscribe(self.alice, self.vase_blue)
        red = self.subscribe(self.bob, self.vase_red, alert_type="price_drop")
        self.assertEqual((blue.subscription_price, red.subscription_price), (10.0, 12.0))
        # only the red variant gets cheaper
        self.env["product.pricelist.item"].create({
            "pricelist_id": self.pricelist.id, "applied_on": "0_product_variant",
            "product_id": self.vase_red.id, "compute_price": "fixed", "fixed_price": 9.0,
        })
        self.run_engine()
        self.assertFalse(self.notifications(blue))
        self.assertEqual(self.notifications(red).new_price, 9.0)
        # stock of the blue variant does not wake the red waiting list
        waiting_red = self.subscribe(self.alice, self.vase_red, alert_type="back_in_stock")
        self.set_stock(self.vase_blue, 4)
        self.run_engine()
        self.assertFalse(self.notifications(waiting_red))
        self.set_stock(self.vase_red, 1)
        self.run_engine()
        self.assertEqual(len(self.notifications(waiting_red)), 1)

    def test_10_any_variant_subscription(self):
        alert = self.subscribe(self.alice, self.vase, alert_type="back_in_stock")
        self.assertFalse(alert.product_id)
        self.set_stock(self.vase_red, 1)
        self.run_engine()
        self.assertEqual(len(self.notifications(alert)), 1)

    def test_11_digest_groups_price_drops(self):
        a1 = self.subscribe(self.alice, self.notebook_variant, delivery_mode="digest")
        a2 = self.subscribe(self.alice, self.vase_blue, delivery_mode="digest")
        self.notebook.list_price = 4.0
        self.vase.list_price = 8.0
        self.run_engine()
        items = self.notifications(a1 | a2)
        self.assertEqual(set(items.mapped("state")), {"digest"})
        self.Notification._cron_send_notifications()
        self.assertFalse(self.env["mail.mail"].search([("subject", "ilike", "Price Drop Alert"),
                                                       ("id", ">=", self.first_mail_id)]))
        self.Notification._cron_send_digest()
        digest = self.Notification.search([("kind", "=", "digest")])
        self.assertEqual(len(digest), 1)
        self.assertEqual(digest.digest_item_ids, items)
        mails = self.deliver_emails()
        self.assertEqual(len(mails), 1)
        self.assertIn("Blue Notebook", mails.body_html)
        self.assertIn("Ribbed Vase", mails.body_html)
        self.assertEqual(set(items.mapped("state")), {"sent"})

    def test_12_resubscribe_reuses_record(self):
        a1 = self.subscribe(self.alice, self.notebook_variant)
        a1.action_unsubscribe()
        a2 = self.subscribe(self.alice, self.notebook_variant, target_price=4.0)
        self.assertEqual(a1, a2)
        self.assertEqual(a2.state, "active")
        self.assertEqual(a2.target_price, 4.0)

    def test_13_click_and_order_attribution(self):
        alert = self.subscribe(self.alice, self.notebook_variant)
        self.notebook.list_price = 4.0
        self.run_engine()
        self.deliver_emails()
        notif = self.notifications(alert)
        notif._register_click()
        self.assertEqual(notif.click_count, 1)
        self.set_stock(self.notebook_variant, 5)
        order = self.env["sale.order"].create({
            "partner_id": self.alice.id, "website_id": self.website.id,
            "order_line": [(0, 0, {"product_id": self.notebook_variant.id, "product_uom_qty": 1})],
        })
        order.action_confirm()
        self.assertEqual(notif.order_id, order)

    def test_14_settings_switches(self):
        ICP = self.env["ir.config_parameter"].sudo()
        ICP.set_bool(P + "price_drop_enabled", False)
        self.assertFalse(self.Alert._afk_settings()["price_drop_enabled"])
        with self.assertRaises(UserError):
            self.subscribe(self.alice, self.notebook_variant)

    def test_15_portal_access_rules(self):
        portal_user = self.env["res.users"].create({
            "name": "Portal Alice", "login": "portal_alice_alerts", "email": "palice@example.com",
            "group_ids": [(6, 0, [self.env.ref("base.group_portal").id])],
        })
        mine = self.subscribe(portal_user.partner_id, self.notebook_variant)
        other = self.subscribe(self.bob, self.notebook_variant)
        visible = self.Alert.with_user(portal_user).search([("id", "in", (mine | other).ids)])
        self.assertEqual(visible, mine)

    def test_16_whatsapp_payload(self):
        ICP = self.env["ir.config_parameter"].sudo()
        ICP.set_bool(P + "whatsapp_enabled", True)
        ICP.set_str(P + "whatsapp_phone_number_id", "123")
        ICP.set_str(P + "whatsapp_token", "token")
        alert = self.subscribe(self.alice, self.notebook_variant, whatsapp_number="+965 5000-1234",
                               whatsapp_consent=True)
        self.assertEqual(alert.whatsapp_number, "96550001234")
        self.notebook.list_price = 4.0
        self.run_engine()
        notif = self.notifications(alert, "whatsapp")
        self.assertEqual(len(notif), 1)

        class Response:
            ok = True
            status_code = 200
            reason = "OK"

            @staticmethod
            def json():
                return {"messages": [{"id": "wamid.TEST"}]}

        with patch("odoo.addons.afkary_product_alerts.models.whatsapp.requests.post", return_value=Response()) as post:
            self.Notification._cron_send_notifications()
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["to"], "96550001234")
        self.assertEqual(payload["template"]["name"], "afkary_price_drop")
        self.assertEqual(notif.state, "sent")
        self.assertEqual(notif.external_id, "wamid.TEST")
