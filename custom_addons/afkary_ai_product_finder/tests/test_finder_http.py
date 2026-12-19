import json
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import HttpCase, new_test_user, tagged

from ..models.afkary_ai_provider import ProviderError
from ..tools.intent import new_intent, new_item

PROVIDER = "odoo.addons.afkary_ai_product_finder.models.afkary_ai_provider.AfkaryAiProvider"


@tagged("post_install", "-at_install")
class TestFinder(HttpCase):
    """Through HTTP, as a visitor. Names are invented words so that the products
    of the database cannot answer in place of those of the test."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["website"].search([]).afk_ai_enabled = False
        cls.website = cls.env["website"].search([], limit=1)
        cls.website.write({
            "afk_ai_enabled": True, "afk_ai_provider": "none", "afk_ai_threshold": 30, "afk_ai_max_results": 12,
            "afk_ai_recommend": True, "afk_ai_memory": True, "afk_ai_suggestions": False,
        })
        cls.company = cls.website.company_id
        cls.env = cls.env(context={**cls.env.context, "allowed_company_ids": cls.company.ids})
        cls.category = cls.env["product.public.category"].create({"name": "Zorblex Corner"})
        cls.color = cls.env["product.attribute"].create({"name": "Colour", "create_variant": "always"})
        cls.red, cls.blue = cls.env["product.attribute.value"].create([
            {"name": name, "attribute_id": cls.color.id} for name in ("Red", "Blue")])
        cls.notebook = cls._product("Zorblex notebook", 1.5, attribute_line_ids=[Command.create({
            "attribute_id": cls.color.id, "value_ids": [Command.set([cls.red.id, cls.blue.id])]})])
        cls.pen = cls._product("Zorblex pen", 0.4)
        cls.lamp = cls._product("Quvvit lamp", 9)  # only its category is called Zorblex

    @classmethod
    def _product(cls, name, price, **values):
        return cls.env["product.template"].create({
            "name": name, "list_price": price, "is_published": True, "sale_ok": True, "taxes_id": False,
            "public_categ_ids": [Command.set(cls.category.ids)], "company_id": cls.company.id,
            "type": "consu", **values,
        })

    def rpc(self, url, **params):
        response = self.url_open(url, json.dumps({"params": params}), headers={"Content-Type": "application/json"}).json()
        self.assertNotIn("error", response, response.get("error"))
        return response["result"]

    def ask(self, message):
        return self.rpc("/afkary/finder/ask", message=message)

    def cards(self, reply, group=0):
        return reply["groups"][group]["cards"] if len(reply["groups"]) > group else []

    def names(self, reply, group=0):
        return [card["name"] for card in self.cards(reply, group)]

    def add(self, item):
        return self.rpc(
            "/shop/cart/add", product_template_id=item["template_id"], product_id=item["product_id"],
            quantity=item["quantity"], afk_finder=True)

    # ------------------------------------------------------------------ search

    def test_exact_and_alternatives(self):
        card = self.cards(self.ask("blue zorblex notebook"))[0]
        self.assertEqual((card["name"], card["variant"], card["notes"]), ("Zorblex notebook", "Blue", []))
        blue = self.notebook.product_variant_ids.filtered(
            lambda p: p.product_template_attribute_value_ids.product_attribute_value_id == self.blue)
        self.assertEqual(card["product_id"], blue.id)
        # Green does not exist: never presented as a match.
        reply = self.ask("green zorblex notebook")
        self.assertIn("couldn't find an exact match", reply["text"])
        self.assertEqual(self.cards(reply)[0]["notes"], ["Comes in: Red, Blue"])

    def test_not_found(self):
        reply = self.ask("grumblefitz")
        self.assertIn("don't have", reply["text"])
        self.assertNotIn("Zorblex notebook", self.names(reply))

    def test_budget_and_units(self):
        self.assertEqual(self.names(self.ask("zorblex pen below 500 fils")), ["Zorblex pen"])
        reply = self.ask("zorblex notebook under 1 KWD")
        self.assertIn("couldn't find an exact match", reply["text"])
        self.assertEqual(self.cards(reply)[0]["notes"], ["Above your budget"])

    def test_typing_mistake(self):
        self.assertEqual(self.names(self.ask("zorblx notebook")), ["Zorblex notebook"])

    def test_switch(self):
        """The list in the configuration menu switches one website without touching the others."""
        other = self.env["website"].create({"name": "Other website", "afk_ai_enabled": True})
        self.assertIn("afk_finder_fab", self.url_open("/").text)
        action = self.env.ref("afkary_ai_product_finder.website_action_ai_switch")
        self.assertLessEqual(self.website | other, self.env["website"].search([]))
        self.assertEqual((action.res_model, action.domain), ("website", False))
        self.website.afk_ai_enabled = False
        self.assertNotIn("afk_finder_fab", self.url_open("/").text)
        self.assertTrue(other.afk_ai_enabled)

    def test_order_by_price(self):
        """A lowest price starts from it, even when a dearer product sells better."""
        self._product("Zorblex chest", 900)
        self._product("Zorblex ruler", 3)
        with patch.object(self.env.registry["product.template"], "_afk_popularity", lambda templates: {
            template.id: template.list_price for template in templates
        }):
            self.assertEqual(self.names(self.ask("zorblex above 1 kd"))[:3], ["Zorblex notebook", "Zorblex ruler", "Zorblex chest"])
            self.rpc("/afkary/finder/clear")
            reply = self.ask("zorblex above 5000 kd")
        self.assertIn("couldn't find an exact match", reply["text"])
        self.assertEqual(self.names(reply)[0], "Zorblex chest")

    def test_unknown_word(self):
        """A word the shop does not know must not hide the product, nor be ignored in silence."""
        reply = self.ask("i am looking for a blorptastic zorblex pen")
        self.assertIn("couldn't find an exact match", reply["text"])
        self.assertEqual((self.names(reply)[0], self.cards(reply)[0]["notes"]), ("Zorblex pen", ["Not exactly as described"]))

    def test_visibility(self):
        other_company = self.env["res.company"].create({"name": "Elsewhere"})
        self._product("Wumpish hidden", 1, is_published=False)
        self._product("Wumpish unsellable", 1, sale_ok=False)
        self._product("Wumpish archived", 1, active=False)
        self._product("Wumpish foreign", 1, company_id=other_company.id)
        self._product("Wumpish other site", 1, website_id=self.env["website"].create({"name": "Other"}).id)
        self._product("Wumpish visible", 1)
        self.assertEqual(self.names(self.ask("wumpish")), ["Wumpish visible"])
        # Not even for staff, who could see the unpublished one on the shop.
        self.authenticate("admin", "admin")
        self.assertEqual(self.names(self.ask("wumpish")), ["Wumpish visible"])

    def test_ecommerce_restricted(self):
        self.website.ecommerce_access = "logged_in"
        self.assertEqual(self.ask("zorblex"), {})

    # ------------------------------------------------------------------ prices

    def test_price_is_the_shop_price(self):
        """Pricelist discount and tax display: same figures as the product page."""
        pricelist = self.env["product.pricelist"].create({
            "name": "Test", "website_id": self.website.id, "selectable": True, "sequence": -100,
            "currency_id": self.website.currency_id.id, "company_id": self.company.id,
            "item_ids": [Command.create({
                "product_tmpl_id": self.notebook.id, "compute_price": "discount", "price_discount": 20})],
        })
        self.env["product.pricelist"].search([("id", "!=", pricelist.id)]).active = False
        self.notebook.taxes_id = self.env["account.tax"].create({
            "name": "10%", "amount": 10, "type_tax_use": "sale", "company_id": self.company.id,
            "country_id": (self.company.account_fiscal_country_id or self.env.ref("base.kw")).id,
            "tax_group_id": self.env["account.tax.group"].create({"name": "T", "company_id": self.company.id}).id,
        })
        self.website.tax_display = "tax_included"
        card = self.cards(self.ask("zorblex notebook"))[0]
        info = self.rpc(
            "/website_sale/get_combination_info", product_template_id=self.notebook.id,
            product_id=card["product_id"], combination=card["ptav_ids"], add_qty=1)
        self.assertAlmostEqual(info["price"], 1.5 * 0.8 * 1.1, 3)
        self.assertIn(f"{info['price']:.2f}", card["price"])
        self.assertIn(f"{info['list_price']:.2f}", card["old_price"])
        # 1.5 before discount: the budget is compared with what the customer pays.
        self.assertEqual(self.names(self.ask("zorblex notebook under 1.4 KWD")), ["Zorblex notebook"])

    def test_variant_extra_price_and_budget(self):
        ptav = self.notebook.attribute_line_ids.product_template_value_ids.filtered(
            lambda p: p.product_attribute_value_id == self.blue)
        ptav.price_extra = 3
        reply = self.ask("blue zorblex notebook under 2 KWD")
        self.assertIn("couldn't find an exact match", reply["text"])
        self.assertIn("4.50", self.cards(reply)[0]["price"])

    # ------------------------------------------------------------ conversation

    def test_conversation_to_cart(self):
        self.ask("zorblex corner products")
        reply = self.ask("which one is the cheapest?")
        self.assertIn("Zorblex pen", reply["text"])
        self.assertIn("0.40", reply["text"])
        reply = self.ask("add two to my cart")
        self.assertEqual([(item["product_id"], item["quantity"]) for item in reply["cart"]],
                         [(self.pen.product_variant_id.id, 2)])
        # Nothing is confirmed before the cart has it.
        self.assertEqual(self.rpc("/afkary/finder/added"), {})
        self.add(reply["cart"][0])
        self.assertEqual(self.rpc("/afkary/finder/added")["text"], "Added to your cart: 2 × Zorblex pen.")
        self.assertEqual(self.rpc("/afkary/finder/added"), {})
        event = self.env["afkary.ai.event"].search([("type", "=", "cart")], limit=1)
        self.assertEqual((event.product_tmpl_id, event.quantity), (self.pen, 2))
        self.assertEqual(event.order_id.order_line.product_id, self.pen.product_variant_id)

    def test_follow_up_and_memory(self):
        self.ask("zorblex notebook")
        self.assertEqual(self.cards(self.ask("only in blue"))[0]["variant"], "Blue")
        self.website.afk_ai_memory = False
        self.rpc("/afkary/finder/clear")
        self.ask("zorblex notebook")
        self.assertNotIn("Zorblex notebook", self.names(self.ask("only in green")))

    def test_several_products_and_compare(self):
        reply = self.ask("5 zorblex notebooks and 3 zorblex pens")
        self.assertEqual([group["title"] for group in reply["groups"]], ["5 × zorblex notebooks", "3 × zorblex pens"])
        self.assertEqual([self.cards(reply, i)[0]["quantity"] for i in (0, 1)], [5, 3])
        reply = self.ask("compare 1 and 2")
        self.assertEqual(reply["table"][0]["label"], "Price")
        self.assertEqual(len(reply["table"][0]["values"]), 2)

    def test_people_and_sets(self):
        self._product("Brindlewock plates, set of 4", 8)
        self.assertEqual(self.cards(self.ask("brindlewock plates for 10 people"))[0]["quantity"], 3)

    def test_load_more(self):
        for index in range(7):
            self._product(f"Flumsy item {index}", 1 + index)
        reply = self.ask("flumsy")
        self.assertEqual((len(self.cards(reply)), reply["remaining"]), (4, 3))
        more = self.rpc("/afkary/finder/more")
        self.assertEqual((len(self.cards(more)), more["remaining"]), (3, 0))
        self.assertEqual([card["number"] for card in self.cards(more)], [5, 6, 7])
        self.website.afk_ai_max_results = 5
        self.assertEqual(self.ask("flumsy")["remaining"], 1)

    def test_stock(self):
        lantern = self._product("Yadgil lantern", 5, is_storable=True, allow_out_of_stock_order=False)
        card = self.cards(self.ask("yadgil lantern"))[0]
        self.assertEqual((card["stock"]["state"], card["can_add"]), ("out", False))
        self.assertIn("exact match", self.ask("yadgil lantern in stock")["text"])
        self.ask("yadgil lantern")
        reply = self.ask("add it to my cart")
        self.assertEqual((reply["cart"], reply["text"]), ([], "Yadgil lantern is out of stock."))
        location = self.env["stock.warehouse"].search([("company_id", "=", self.company.id)], limit=1).lot_stock_id
        self.env["stock.quant"]._update_available_quantity(lantern.product_variant_id, location, 5)
        self.assertEqual(self.cards(self.ask("yadgil lantern in stock"))[0]["stock"]["state"], "in")

    def test_related(self):
        self.notebook.accessory_product_ids = self.pen.product_variant_id
        self.ask("zorblex notebook")
        reply = self.ask("what goes with number 1")
        self.assertEqual((reply["groups"][0]["title"], self.names(reply)), ("Accessories", ["Zorblex pen"]))

    # ---------------------------------------------------------------------- AI

    def _use_ai(self, limit=0):
        self.website.write({
            "afk_ai_provider": "claude", "afk_ai_api_key": "secret-key", "afk_ai_daily_limit": limit})

    def test_ai_only_interprets(self):
        self._use_ai()
        wish = new_intent(items=[new_item(phrases=["zorblex notebook"], colors=["blue"])])
        with patch(f"{PROVIDER}._interpret", return_value=wish) as interpret:
            card = self.cards(self.ask("I want to write things down in the colour of the sky"))[0]
            self.assertEqual((card["name"], card["variant"]), ("Zorblex notebook", "Blue"))
            # No product, price or customer data leaves Odoo.
            _website, message, context, vocabulary = interpret.call_args.args
            self.assertEqual((message, context), ("I want to write things down in the colour of the sky", {}))
            instructions = self.env["afkary.ai.provider"]._instructions(vocabulary)
            self.assertIn("Zorblex Corner", instructions)
            self.assertNotIn("Zorblex notebook", instructions)
            # The same question is not paid twice, small talk never is.
            self.rpc("/afkary/finder/clear")
            self.ask("I want to write things down in the colour of the sky")
            self.ask("hello")
            self.assertEqual(interpret.call_count, 1)
        sources = self.env["afkary.ai.search"].search([], limit=3).mapped("source")
        self.assertEqual(sources, ["rules", "ai_cached", "ai"])

    def test_ai_failure_and_limit(self):
        self._use_ai()
        with patch(f"{PROVIDER}._interpret", side_effect=ProviderError("down")) as interpret, \
                self.assertLogs("odoo.addons.afkary_ai_product_finder.models.assistant", "WARNING"):
            self.assertEqual(self.names(self.ask("a zorblex notebook please")), ["Zorblex notebook"])
            self.assertEqual(self.names(self.ask("any zorblex notebook")), ["Zorblex notebook"])
            self.assertEqual(interpret.call_count, 1, "the provider is left alone for a while after a failure")
        self._use_ai(limit=1)
        self.env["afkary.ai.search"].create({"website_id": self.website.id, "source": "ai"})
        with patch(f"{PROVIDER}._interpret") as interpret:
            self.ask("one more zorblex notebook")
            interpret.assert_not_called()

    def test_key_is_private(self):
        self._use_ai()
        self.assertNotIn("secret-key", self.url_open("/").text)
        designer = new_test_user(self.env, "finder_designer", "website.group_website_designer,base.group_user")
        with self.assertRaises(AccessError):
            self.website.with_user(designer).read(["afk_ai_api_key"])
        with self.assertRaises(AccessError):
            self.website.with_user(self.env.ref("base.public_user")).afk_ai_api_key  # noqa: B018

    # ---------------------------------------------------- settings, statistics

    def test_disabled(self):
        self.assertIn("afk_finder_fab", self.url_open("/").text)
        self.website.afk_ai_enabled = False
        self.assertNotIn("afk_finder_fab", self.url_open("/").text)
        self.assertEqual(self.ask("zorblex"), {})

    def test_settings_limits(self):
        for values in ({"afk_ai_max_results": 0}, {"afk_ai_threshold": 101}, {"afk_ai_daily_limit": -1}):
            with self.assertRaises(ValidationError):
                self.website.write(values)

    def test_settings_form(self):
        settings = self.env["res.config.settings"].create({
            "website_id": self.website.id, "afk_ai_provider": "claude", "afk_ai_api_key": "typed-key", "afk_ai_max_results": 8})
        settings.execute()
        self.assertEqual((self.website.afk_ai_provider, self.website.afk_ai_api_key, self.website.afk_ai_max_results),
                         ("claude", "typed-key", 8))
        answer = new_intent(price_max=5)
        with patch(f"{PROVIDER}._interpret", return_value=answer):
            self.assertEqual(settings.action_afk_ai_test()["params"]["type"], "success")
        with patch(f"{PROVIDER}._interpret", side_effect=ProviderError("refused")), self.assertRaises(UserError):
            settings.action_afk_ai_test()

    def test_bad_input(self):
        self.assertEqual(self.ask(""), {})
        self.assertEqual(self.rpc("/afkary/finder/ask", message=["x"]), {})
        for message in ("%_%'\"; DROP TABLE product_template; --", "<script>alert(1)</script>", "vase " * 500, "\x00\x07 %%%"):
            self.ask(message)
        self.assertEqual(self.rpc("/afkary/finder/similar", template_id="1 or 1=1"), {})

    def test_message_rate(self):
        for _index in range(20):
            self.ask("thanks")
        self.assertIn("wait a minute", self.ask("thanks")["text"])

    def test_statistics(self):
        self.ask("zorblex notebook")
        self.rpc("/afkary/finder/viewed", template_id=self.notebook.id)
        self.rpc("/afkary/finder/viewed", template_id=self.notebook.id)  # counted once
        self.rpc("/afkary/finder/viewed", template_id=self.lamp.id + 100000)  # never shown
        self.ask("add one to my cart")
        self.add({"template_id": self.notebook.id, "product_id": self.notebook.product_variant_id.id, "quantity": 1})
        self.ask("grumblefitz, call me on +965 1234 5678 or me@example.com")
        message = self.env["afkary.ai.search"].search([], limit=1)
        self.assertNotIn("1234", message.message)
        self.assertNotIn("example.com", message.message)
        self.assertTrue(message.no_match)

        conversation = message.conversation
        self.env["afkary.ai.search"].search([("conversation", "!=", conversation)]).unlink()
        events = self.env["afkary.ai.event"].search([("conversation", "=", conversation)])
        self.assertEqual(sorted(events.mapped("type")), ["cart", "view"])
        overview = self.env["afkary.ai.overview"].create({"website_id": self.website.id})
        self.assertEqual((overview.conversation_count, overview.no_match_count, overview.conversion_rate), (1, 1, 0))
        events.order_id.action_confirm()
        designer = new_test_user(self.env, "finder_designer", "website.group_website_designer,base.group_user")
        overview = self.env["afkary.ai.overview"].with_user(designer).create({"website_id": self.website.id})
        self.assertEqual(overview.conversion_rate, 1)
        self.assertIn("Zorblex notebook", overview.top_html)
