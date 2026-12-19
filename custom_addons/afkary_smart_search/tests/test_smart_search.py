from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged

from odoo.addons.afkary_smart_search.tools import normalize_text, term_variants
from odoo.addons.afkary_smart_search.controllers.main import AfkarySmartSearchShop
from odoo.addons.website_sale.tests.common import MockRequest


@tagged("post_install", "-at_install", "afkary_smart_search")
class TestNormalize(TransactionCase):

    def test_arabic_variants(self):
        self.assertEqual(normalize_text("أَلْعَاب"), normalize_text("العاب"))
        self.assertEqual(normalize_text("إبريق"), normalize_text("ابريق"))
        self.assertEqual(normalize_text("آنية"), normalize_text("انيه"))
        self.assertEqual(normalize_text("قارورة"), normalize_text("قاروره"))
        self.assertEqual(normalize_text("مستشفى"), normalize_text("مستشفي"))
        self.assertEqual(normalize_text("موزّع"), normalize_text("موزع"))
        self.assertEqual(normalize_text("كـــوب"), normalize_text("كوب"))
        self.assertEqual(normalize_text("٤٥×٤٥"), "45×45")

    def test_latin(self):
        self.assertEqual(normalize_text("  Café   KITCHEN "), "cafe kitchen")
        self.assertEqual(normalize_text(""), "")
        self.assertEqual(normalize_text(None), "")

    def test_article_variant(self):
        self.assertEqual(term_variants("الألعاب"), ["الالعاب", "العاب"])
        self.assertEqual(term_variants("ال"), ["ال"])
        self.assertEqual(term_variants("َ"), [])


class SmartSearchCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("ar_001")
        cls.website = cls.env.ref("base.default_website")
        cls.Template = cls.env["product.template"].with_context(lang="en_US")
        cls.parent_categ = cls.env["product.public.category"].create({"name": "Zqxparent Home"})
        cls.categ = cls.env["product.public.category"].create({
            "name": "Zqx Kitchen Tools", "parent_id": cls.parent_categ.id,
        })
        cls.categ.with_context(lang="ar_001").name = "أدوات مطبخ زقكس"

        def make(name_en, name_ar=None, code=None, published=True, **vals):
            template = cls.Template.create({
                "name": name_en,
                "is_published": published,
                "sale_ok": True,
                "list_price": 2.5,
                "website_id": cls.website.id,
                **vals,
            })
            if name_ar:
                template.with_context(lang="ar_001").name = name_ar
            if code:
                template.product_variant_id.default_code = code
            return template

        cls.bottle = make("Zqx Water Bottle", "قارورة ماء زقكس", code="ZQX-BTL-01")
        cls.organizer = make(
            "Zqx Kitchen Organizer", "منظم مطبخ زقكس", code="ZQX-ORG-07",
            public_categ_ids=[(4, cls.categ.id)],
        )
        cls.box = make("Zqx Box", "صندوق زقكس")
        cls.storage_box = make("Zqx Storage Box", "صندوق تخزين زقكس")
        cls.toys = make("Zqx Toys Set", "ألعاب زقكس")
        cls.hidden = make("Zqx Secret Organizer", "منظم سري زقكس", published=False)
        cls.options = {
            "displayDescription": True,
            "displayDetail": True,
            "displayExtraDetail": True,
            "displayExtraLink": True,
            "displayImage": True,
            "allowFuzzy": True,
            "display_currency": cls.website.currency_id,
        }

    def _search(self, term, lang="en_US", relevance=False, user=None, fuzzy=True):
        env = self.env(user=user or self.env.ref("base.public_user"), context={
            "lang": lang, "afk_relevance": relevance,
        })
        website = self.website.with_env(env)
        with MockRequest(env, website=website):
            count, details, _fuzzy = website._search_with_fuzzy(
                "products", term, 0, 50, "name asc", dict(self.options, allowFuzzy=fuzzy)
            )
        products = next(d["results"] for d in details if d["model"] == "product.template")
        return products


@tagged("post_install", "-at_install", "afkary_smart_search")
class TestSmartSearch(SmartSearchCommon):

    def test_keys_contain_both_languages(self):
        key = self.organizer.afk_search_key
        self.assertIn("zqx kitchen organizer", key)
        self.assertIn(normalize_text("منظم مطبخ زقكس"), key)
        self.assertIn("zqx-org-07", key)
        self.assertIn(normalize_text("أدوات مطبخ زقكس"), key)

    def test_key_follows_translation_changes(self):
        self.box.with_context(lang="ar_001").name = "علبة زقكس"
        self.assertIn(normalize_text("علبة زقكس"), self.box.afk_search_key)

    def test_english_name_full_and_partial(self):
        self.assertIn(self.bottle, self._search("Zqx Water Bottle"))
        self.assertIn(self.bottle, self._search("water bott"))
        self.assertIn(self.bottle, self._search("ZQX WATER"))

    def test_arabic_on_english_site_and_reverse(self):
        self.assertIn(self.organizer, self._search("منظم مطبخ", lang="en_US"))
        self.assertIn(self.organizer, self._search("kitchen organizer", lang="ar_001"))

    def test_arabic_spelling_variants(self):
        self.assertIn(self.bottle, self._search("قاروره ماء"))
        self.assertIn(self.toys, self._search("العاب زقكس"))
        self.assertIn(self.toys, self._search("الألعاب"))
        self.assertIn(self.organizer, self._search("مُنَظِّم"))

    def test_mixed_languages(self):
        self.assertIn(self.storage_box, self._search("storage صندوق"))

    def test_sku(self):
        self.assertIn(self.bottle, self._search("ZQX-BTL-01"))
        self.assertIn(self.organizer, self._search("zqx-org"))

    def test_category_name_in_other_language(self):
        self.assertIn(self.organizer, self._search("أدوات مطبخ زقكس", lang="en_US"))

    def test_parent_category_name(self):
        self.assertIn(self.organizer, self._search("zqxparent", fuzzy=False))
        self.parent_categ.name = "Zqxrenamed Home"
        self.assertIn(self.organizer, self._search("zqxrenamed", fuzzy=False))

    def test_synonyms(self):
        self.env["afkary.search.synonym"].create({"terms": "flask, قارورة"})
        self.assertIn(self.bottle, self._search("flask zqx"))

    def test_unpublished_hidden(self):
        found = self._search("Secret Organizer")
        self.assertNotIn(self.hidden, found)
        found = self._search("منظم سري")
        self.assertNotIn(self.hidden, found)

    def test_hidden_tag_not_searchable(self):
        tags = self.env["product.tag"].create([
            {"name": "Zqxvisibletag"},
            {"name": "Zqxhiddentag", "visible_to_customers": False},
        ])
        self.box.product_tag_ids = tags
        self.assertIn(self.box, self._search("zqxvisibletag", fuzzy=False))
        self.assertNotIn(self.box, self._search("zqxhiddentag", fuzzy=False))

    def test_special_characters(self):
        for term in ("%", "_", "\\", "'", '"', "<script>alert(1)</script>", "zqx%box", "--"):
            found = self._search(term)
            self.assertNotIn(self.hidden, found)
        # "%" must be a literal character, not a wildcard matching everything.
        self.assertNotIn(self.box, self._search("zqx%box", fuzzy=False))

    def test_empty_search_does_not_fail(self):
        self._search("")
        self._search("   ")

    def test_relevance_ranking(self):
        found = self._search("zqx box", relevance=True)
        self.assertEqual(found[:1], self.box, "Exact name first")
        self.assertLess(list(found).index(self.box), list(found).index(self.storage_box))
        found = self._search("ZQX-ORG-07", relevance=True)
        self.assertEqual(found[:1], self.organizer, "Exact internal reference first")

    def test_shop_domain_uses_key(self):
        with MockRequest(self.env, website=self.website):
            domain = AfkarySmartSearchShop()._get_shop_domain("منظم", None, {})
        self.assertTrue(self.organizer.filtered_domain(domain))


@tagged("post_install", "-at_install", "afkary_smart_search")
class TestSearchLog(TransactionCase):

    def test_log_and_trending(self):
        website = self.env.ref("base.default_website")
        Log = self.env["afkary.search.log"]
        self.assertFalse(Log._log_search("   ", 3, website, "en_US"))
        for _i in range(3):
            Log._log_search("Zqx  Lamp", 2, website, "en_US")
        Log._log_search("zqx nothing", 0, website, "en_US")
        log = Log.search([("normalized_term", "=", "zqx nothing")])
        self.assertTrue(log.zero_result)
        self.assertEqual(log.term, "zqx nothing")
        trending = Log._get_trending(website, "en_US")
        self.assertIn("Zqx Lamp", trending)
        self.assertNotIn("zqx nothing", trending)
        self.env["ir.config_parameter"].sudo().set_int(
            "afkary_smart_search.trending_min_count", 0
        )
        self.assertEqual(Log._get_trending(website, "en_US"), [])

    def test_term_is_capped(self):
        website = self.env.ref("base.default_website")
        log = self.env["afkary.search.log"]._log_search("x" * 500, 0, website, "en_US")
        self.assertEqual(len(log.term), 80)

    def test_popular_url_must_be_local(self):
        Popular = self.env["afkary.search.popular"]
        with self.assertRaises(Exception):
            Popular.create({"name": "Bad", "url": "https://example.com"})
        with self.assertRaises(Exception):
            Popular.create({"name": "Bad", "url": "//example.com"})
        Popular.create({"name": "Good", "url": "/shop?search=lamp"})


@tagged("post_install", "-at_install", "afkary_smart_search")
class TestPopularLinks(SmartSearchCommon):

    def _labels(self, day="2026-12-15"):
        env = self.env(user=self.env.ref("base.public_user"))
        with (
            freeze_time(f"{day} 12:00:00"),
            MockRequest(env, website=self.website.with_env(env)) as request,
        ):
            website = request.env.website
            links = website.env["afkary.search.popular"]._get_for_website(website)
        return {link["label"]: link["url"] for link in links}

    def _link(self, name, **vals):
        return self.env["afkary.search.popular"].create({"name": name, **vals})

    def test_yearly_season_over_new_year(self):
        self._link("Zqx Winter", url="/shop?search=zqxwinter", repeat_yearly=True,
                   date_from="2026-11-01", date_to="2027-02-28")
        for day in ("2026-11-01", "2026-12-15", "2027-01-01", "2027-02-28", "2029-12-01"):
            self.assertIn("Zqx Winter", self._labels(day), day)
        for day in ("2026-10-31", "2027-03-01", "2028-07-15"):
            self.assertNotIn("Zqx Winter", self._labels(day), day)

    def test_yearly_season_within_year(self):
        self._link("Zqx Summer", url="/shop?search=zqxsummer", repeat_yearly=True,
                   date_from="2027-06-01", date_to="2027-08-31")
        self.assertIn("Zqx Summer", self._labels("2028-07-01"))
        self.assertNotIn("Zqx Summer", self._labels("2028-09-01"))

    def test_one_time_season(self):
        self._link("Zqx Ramadan", url="/shop?search=zqxramadan",
                   date_from="2027-01-18", date_to="2027-03-12")
        self.assertNotIn("Zqx Ramadan", self._labels("2027-01-17"))
        self.assertIn("Zqx Ramadan", self._labels("2027-03-12"))
        self.assertNotIn("Zqx Ramadan", self._labels("2028-02-01"))

    def test_category_link_hidden_when_empty(self):
        empty = self.env["product.public.category"].create({"name": "Zqx Empty"})
        self._link("Zqx Empty Season", category_id=empty.id)
        # The parent category has no product itself, its child does.
        self._link("Zqx Season", category_id=self.parent_categ.id)
        self._link("Zqx Season Again", category_id=self.parent_categ.id)
        labels = self._labels()
        self.assertNotIn("Zqx Empty Season", labels)
        self.assertNotIn("Zqx Season Again", labels, "One link per page")
        self.assertEqual(labels["Zqx Season"], self.parent_categ.website_url)
        self.organizer.is_published = False
        self.assertNotIn("Zqx Season", self._labels())

    def test_category_of_other_website_hidden(self):
        other = self.env["website"].create({"name": "Zqx Other Website"})
        self._link("Zqx Season", category_id=self.parent_categ.id)
        self.assertIn("Zqx Season", self._labels())
        self.parent_categ.website_id = other
        self.assertNotIn("Zqx Season", self._labels())

    def test_constraints(self):
        for vals in (
            {},
            {"url": "/shop", "date_from": "2027-02-01", "date_to": "2027-01-01"},
            {"url": "/shop", "date_from": "2027-02-01", "repeat_yearly": True},
            {"url": "/shop", "date_from": "2026-01-01", "date_to": "2027-06-01",
             "repeat_yearly": True},
        ):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self._link("Zqx Bad", **vals)


@tagged("post_install", "-at_install", "afkary_smart_search")
class TestBestSellers(SmartSearchCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Zqx Customer"})
        cls.products = cls.bottle + cls.box + cls.toys + cls.organizer

        def sell(template, qty, days_ago=1, confirm=True):
            order = cls.env["sale.order"].create({
                "partner_id": cls.partner.id,
                "order_line": [(0, 0, {
                    "product_id": template.product_variant_id.id, "product_uom_qty": qty,
                })],
            })
            if confirm:
                order.action_confirm()
            order.date_order = fields.Datetime.now() - timedelta(days=days_ago)

        sell(cls.box, 2)
        sell(cls.box, 3)
        sell(cls.toys, 4)
        sell(cls.bottle, 50, days_ago=200)  # too old
        sell(cls.organizer, 50, confirm=False)  # only a quotation

    def test_order(self):
        Template = self.env["product.template"].with_user(self.env.ref("base.public_user"))
        domain = [("id", "in", self.products.ids)]
        found = Template.search(domain, order="is_published desc, afk_units_sold desc, id desc")
        self.assertEqual(found.ids, [self.box.id, self.toys.id, self.organizer.id, self.bottle.id])
        found = Template.search(domain, order="afk_units_sold asc, id", limit=2)
        self.assertEqual(found.ids, sorted([self.bottle.id, self.organizer.id]))

    def test_figure_matches_and_is_internal(self):
        self.assertEqual(self.products.mapped("afk_units_sold"), [0, 5, 4, 0])
        with self.assertRaises(AccessError):
            self.box.with_user(self.env.ref("base.public_user")).read(["afk_units_sold"])

    def test_sort_menu(self):
        self.assertIn("afk_units_sold desc", dict(self.website._get_product_sort_mapping()))


@tagged("post_install", "-at_install", "afkary_smart_search")
class TestSmartSearchHttp(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        website = cls.env.ref("base.default_website")
        cls.product = cls.env["product.template"].create({
            "name": "Zqx Http Lantern",
            "is_published": True,
            "sale_ok": True,
            "list_price": 4.0,
            "standard_price": 1.234,
            "website_id": website.id,
        })

    def test_autocomplete_public_and_no_cost(self):
        result = self.make_jsonrpc_request("/website/snippet/autocomplete", {
            "search_type": "products",
            "term": "zqx http lantern",
            "order": "name asc",
            "limit": 6,
            "max_nb_chars": 50,
            "options": {"allowFuzzy": True},
        })
        self.assertGreaterEqual(result["results_count"], 1)
        flat = str(result)
        self.assertIn("Lantern", flat)
        self.assertNotIn("1.234", flat)

    def test_panel(self):
        result = self.make_jsonrpc_request("/afkary/search/panel", {})
        self.assertEqual(set(result), {"popular", "trending", "categories"})
        for link in result["popular"]:
            self.assertTrue(link["url"].startswith("/"))

    def test_shop_search_logs_and_zero_results_block(self):
        Log = self.env["afkary.search.log"]
        before = Log.search_count([])
        response = self.url_open("/shop?search=zqxnothingmatches")
        self.assertEqual(response.status_code, 200)
        self.assertIn("afk_ss_zero", response.text)
        self.assertEqual(Log.search_count([]), before + 1)
        self.assertTrue(Log.search([], limit=1).zero_result)
        response = self.url_open("/shop?search=Zqx+Http+Lantern")
        self.assertIn("Zqx Http Lantern", response.text)

    def test_best_sellers_page(self):
        response = self.url_open("/shop?order=afk_units_sold+desc")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Best Selling", response.text)
        response = self.url_open("/shop?order=afk_units_sold+desc&search=Zqx+Http+Lantern")
        self.assertIn("Zqx Http Lantern", response.text)
