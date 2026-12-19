from lxml import html

from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSupportData(TransactionCase):
    def setUp(self):
        super().setUp()
        self.website = self.env["website"].with_context(lang="en_US").create({
            "name": "Support Test",
            "afk_support_whatsapp_number": "00965 ١٢٣٤ 5678",
            "afk_support_phone": "+965 2222-3333",
        })

    def test_links(self):
        data = self.website._get_afk_support_data()
        self.assertTrue(data["whatsapp_url"].startswith(
            "https://wa.me/96512345678?text=Hello%20Afkary%20Expo%20Support%20Team%2C"))
        self.assertEqual(data["phone_url"], "tel:+96522223333")
        self.assertFalse(data["hours"])

    def test_custom_texts(self):
        self.website.afk_support_heading = "Need a hand?"
        self.website.afk_support_message = "Hi & hello #1"
        data = self.website._get_afk_support_data()
        self.assertEqual(data["heading"], "Need a hand?")
        self.assertTrue(data["whatsapp_url"].endswith("?text=Hi%20%26%20hello%20%231"))

    def test_nothing_to_show(self):
        self.website.afk_support_visibility = "hidden"
        self.assertFalse(self.website._get_afk_support_data())
        self.website.afk_support_visibility = "all"
        self.website.afk_support_whatsapp = False
        self.assertFalse(self.website._get_afk_support_data()["whatsapp_url"])
        self.website.afk_support_phone = False
        self.assertFalse(self.website._get_afk_support_data())

    def test_invalid_values(self):
        for values in (
            {"afk_support_whatsapp_number": "1800006"},  # no country code
            {"afk_support_phone": "call me"},
            {"afk_support_hours": True, "afk_support_hour_to": 25},
            {"afk_support_hours": True, "afk_support_hour_from": 9, "afk_support_hour_to": 9},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                self.website.write(values)

    def test_hours_label(self):
        label = self.website._get_afk_support_hours_label
        self.assertTrue(label().startswith("Every day, 9:00"))
        self.website.afk_support_fri = False
        self.assertTrue(label().startswith("Saturday – Thursday, "))
        self.website.afk_support_tue = False
        self.assertTrue(label().startswith("Monday, Wednesday, Thursday, Saturday, and Sunday, "))


@tagged("post_install", "-at_install")
class TestSupportPage(HttpCase):
    def _popups(self, url):
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200)
        return html.fromstring(response.content).xpath(
            "//div[@id='wrapwrap']/div[contains(@class, 'afk_support ')]")

    def test_public_page(self):
        website = self.env["website"].search([], limit=1)  # the one served on localhost
        website.write({"afk_support_whatsapp_number": False, "afk_support_phone": False})
        self.assertFalse(self._popups("/contactus"))
        website.write({
            "afk_support_whatsapp_number": "+965 1234 5678",
            "afk_support_position": "left",
        })
        popup, = self._popups("/contactus")
        self.assertIn("afk_support_left", popup.get("class"))
        self.assertTrue(popup.xpath(".//a[starts-with(@href, 'https://wa.me/96512345678')]"))
        self.assertFalse(popup.xpath(".//a[starts-with(@href, 'tel:')]"))
