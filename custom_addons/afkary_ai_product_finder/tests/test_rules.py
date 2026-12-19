from odoo.tests import BaseCase, tagged

from ..tools import rules
from ..tools.intent import clean_intent
from ..tools.text import phrase_matches


@tagged("post_install", "-at_install")
class TestRules(BaseCase):

    def _item(self, message, **kwargs):
        wish = rules.parse(message, **kwargs)
        self.assertEqual(wish["intent"], "search", message)
        return wish, wish["items"][0] if wish["items"] else None

    def test_prices(self):
        for message, low, high in [
            ("vase under 2 KWD", None, 2), ("between 1 and 3 KWD", 1, 3), ("below 500 fils", None, 0.5),
            ("from 750 fils to 2 KWD", 0.75, 2), ("vase over 5 KD", 5, None), ("مزهرية أقل من ٥ دينار", None, 5),
            ("بين 1 و 3 دينار", 1, 3), ("أقل من 500 فلس", None, 0.5), ("something under 5.000 KD", None, 5),
            ("5 kd and above", 5, None), ("vase 5 kd or more", 5, None), ("5 kd or less", None, 5), ("higher than 5 kd", 5, None),
            ("not above 5 kd", None, 5), ("no more than 5 kd", None, 5), ("not less than 5 kd", 5, None), ("minimum 5 kd", 5, None),
            ("5 دينار وأكثر", 5, None), ("مو أكثر من 5 دينار", None, 5), ("5 دينار أو أقل", None, 5), ("لا يقل عن 5 دينار", 5, None),
        ]:
            with self.subTest(message):
                wish = rules.parse(message)
                self.assertEqual((wish["price_min"], wish["price_max"]), (low, high))

    def test_attributes(self):
        wish, item = self._item("blue notebook for school under 2 KWD")
        self.assertEqual((item["phrases"], item["colors"], item["uses"]), (["notebook"], ["blue"], ["school"]))
        item = self._item("black gel pens in packs of 10")[1]
        self.assertEqual((item["phrases"], item["colors"], item["pack_size"]), (["gel pens"], ["black"], 10))
        item = self._item("red and blue markers")[1]
        self.assertEqual((item["phrases"], item["colors"]), (["markers"], ["red", "blue"]))
        item = self._item("office supplies for 20 employees")[1]
        self.assertEqual((item["phrases"], item["people"], item["broad"]), (["office"], 20, True))
        self.assertEqual(self._item("أريد منشفة بيضاء")[1]["colors"], ["white"])

    def test_everyday_phrasing(self):
        for message in (
            "i am looking for drawer", "I'm looking for a drawer", "im looking for drawer", "i am searching for a drawer",
            "do you have drawers?", "where can i find a drawer", "i would like to buy a drawer", "can you help me find a drawer",
            "could you please show me drawers", "i'm after a drawer", "a drawer not too expensive", "how much is the drawer",
        ):
            with self.subTest(message):
                item = self._item(message)[1]
                self.assertIn(item["phrases"], (["drawer"], ["drawers"]))
                self.assertFalse(item["uses"])
        for message in ("انا ابحث عن درج", "ابي اشتري درج", "هل لديكم درج", "أريد شراء درج", "وين القى درج"):
            with self.subTest(message):
                self.assertEqual(self._item(message)[1]["phrases"], ["درج"])
        item = self._item("looking for a drawer for my office")[1]
        self.assertEqual((item["phrases"], item["uses"]), (["drawer"], ["office"]))
        # Still a follow-up when it is about the products shown.
        wish = rules.parse("do you have it in blue", previous=rules.parse("vase"), has_results=True)
        self.assertEqual((wish["items"][0]["phrases"], wish["items"][0]["colors"]), (["vase"], ["blue"]))

    def test_several_products(self):
        wish = rules.parse("5 notebooks, 3 pens and 2 erasers")
        self.assertEqual(
            [(item["quantity"], item["phrases"]) for item in wish["items"]],
            [(5, ["notebooks"]), (3, ["pens"]), (2, ["erasers"])])

    def test_follow_up(self):
        first = rules.parse("notebook under 2 KWD")
        wish = rules.parse("show me only spiral notebooks", previous=first, has_results=True)
        self.assertEqual(wish["items"][0]["phrases"], ["notebook"])
        self.assertEqual(wish["items"][0]["features"], ["spiral"])
        self.assertEqual(wish["price_max"], 2)
        wish = rules.parse("only in blue", previous=first, has_results=True)
        self.assertEqual((wish["items"][0]["colors"], wish["price_max"]), (["blue"], 2))
        # A new product is a new request, not an addition to the previous one.
        wish = rules.parse("black pen", previous=first, has_results=True)
        self.assertEqual((wish["items"][0]["phrases"], wish["price_max"]), (["pen"], None))

    def test_price_follow_up(self):
        """A new limit narrows the previous one, or replaces it when both cannot hold."""
        for first, then, low, high in [
            ("something under 5.000 KD", "above 5 kd", 5, None), ("vase under 5 kd", "above 10 kd", 10, None),
            ("above 10 kd", "under 3 kd", None, 3), ("between 5 and 10 kd", "above 10 kd", 10, None),
            ("between 5 and 10 kd", "under 5 kd", None, 5), ("above 5 kd", "under 20 kd", 5, 20),
            ("under 20 kd", "above 5 kd", 5, 20), ("under 5 kd", "between 8 and 9 kd", 8, 9),
            ("أقل من 5 دينار", "أكثر من 5 دينار", 5, None),
        ]:
            with self.subTest(f"{first} / {then}"):
                wish = rules.parse(then, previous=rules.parse(first), has_results=True)
                self.assertEqual((wish["price_min"], wish["price_max"]), (low, high))
        # "cheaper" stays within the limit the customer gave.
        wish = rules.parse("cheaper", previous=rules.parse("above 5 kd"), has_results=True, focus_price=5)
        self.assertEqual(wish["price_min"], 5)

    def test_intents(self):
        for message, intent, references, quantity in [
            ("Add two to my cart", "add_to_cart", [], 2), ("add 3 of number 2 to my cart", "add_to_cart", [2], 3),
            ("compare the first two", "compare", [1, 2], None), ("قارن الأول والثاني", "compare", [1, 2], None),
            ("similar to number 2", "similar", [2], None), ("أضف حبتين إلى السلة", "add_to_cart", [], 2),
            ("show more", "more", [], None), ("thank you", "chat", [], None),
        ]:
            with self.subTest(message):
                wish = rules.parse(message, has_results=True)
                self.assertEqual((wish["intent"], wish["references"], wish["quantity"]), (intent, references, quantity))
        self.assertEqual(rules.parse("Which one is the cheapest?", has_results=True)["pick"], "cheapest")

    def test_words(self):
        self.assertFalse(phrase_matches(["pen"], ["pencil"]))
        self.assertFalse(phrase_matches(["pen"], ["pendant"]))
        self.assertTrue(phrase_matches(["boxes"], ["box"]))
        self.assertTrue(phrase_matches(["lunch"], ["lunchbox"]))

    def test_untrusted_answer(self):
        """Whatever a provider returns, only known keys, types and sizes get through."""
        self.assertEqual(clean_intent("nonsense")["items"], [])
        wish = clean_intent({
            "intent": "drop", "price_max": "free", "price_min": -4, "sort": "x; --", "references": [2, "a", 0], "evil": 1,
            "items": [{"phrases": ["vase", 3, "x" * 500], "category_ids": [7, 999, "1 or 1=1"], "quantity": -5}] * 50,
        }, {7})
        self.assertEqual((wish["intent"], wish["price_max"], wish["price_min"], wish["sort"]), ("search", None, None, "relevance"))
        self.assertEqual(wish["references"], [2])
        self.assertNotIn("evil", wish)
        self.assertEqual(len(wish["items"]), 6)
        self.assertEqual(wish["items"][0]["category_ids"], [7])
        self.assertLessEqual(max(map(len, wish["items"][0]["phrases"])), 60)
