"""Product search of the assistant: structured request in, real products out.

Everything shown to the customer (names, prices, stock, variants) is read from
Odoo here. The AI provider never sees this step nor writes any of it.
"""

import difflib
import math
import time
from datetime import timedelta

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.http import request
from odoo.tools import format_amount

from odoo.addons.afkary_smart_search.models.product_template import afk_key_domain

from ..tools.lexicon import LEXICONS, NEAR_COLORS, attribute_role, canonical
from ..tools.rules import pack_sizes
from ..tools.text import phrase_matches, stem, tokenize, word_matches

POOL = 300  # candidates read per request, whatever the size of the catalogue
VOCABULARY_MINUTES = 10
CATEGORY_SCORE = 60  # a product found through its category rather than its name
TAG_SCORE = 70  # tags are chosen by the shop: "Gifts", "Ramadan"
NAME_SCORE = 80


class AfkaryAiFinder(models.AbstractModel):
    _name = "afkary.ai.finder"
    _description = "AI product finder: search engine"

    # ------------------------------------------------------------------
    # Catalogue vocabulary (words only, shared by every visitor)
    # ------------------------------------------------------------------

    @api.model
    def _vocabulary(self):
        bucket = int(time.time() / 60 / VOCABULARY_MINUTES)
        return self._get_vocabulary(self.env.website.id, bucket)

    @api.model
    @api.ormcache("website_id", "bucket")
    def _get_vocabulary(self, website_id, bucket):
        """Categories, attribute values and words of the published products."""
        public = self.env["website"].browse(website_id)
        langs = [code for code, _name in self.env["res.lang"].get_installed()]
        products = self._visible_products_domain(public)
        Template = self.env["product.template"].sudo()

        categories = []
        counts = {
            category.id: count
            for category, count in Template._read_group(products, ["public_categ_ids"], ["__count"])
            if category
        }
        with_products = self.env["product.public.category"].sudo().browse(counts).exists()
        for category in with_products.parents_and_self.sorted("id"):
            path = " / ".join(category.parents_and_self.mapped("name"))
            names = {lang: category.with_context(lang=lang).name for lang in langs}
            categories.append({
                "id": category.id, "path": path, "names": names,
                "count": counts.get(category.id, 0),
            })

        values = {}
        lines = self.env["product.template.attribute.line"].sudo().search(
            Domain("product_tmpl_id", "any", products))
        for attribute, attribute_lines in lines.grouped("attribute_id").items():
            role = attribute_role([attribute.with_context(lang=lang).name for lang in langs])
            for value in attribute_lines.value_ids:
                names = [value.with_context(lang=lang).name or "" for lang in langs]
                values[value.id] = {
                    "role": role,
                    "attribute": attribute.name,
                    "names": list(dict.fromkeys(names)),
                    "tokens": [token for name in names for token in tokenize(name)],
                    "keys": set().union(*(canonical(role, name) for name in names)),
                }

        words = set()
        for key in Template.search(products, limit=20000).mapped("afk_search_key"):
            words.update(word for word in tokenize(key) if len(word) >= 4 and not word.isdecimal())
        return {"categories": categories, "values": values, "words": sorted(words)}

    @api.model
    def _visible_products_domain(self, website=None):
        """What any visitor can see on the shop, also when a colleague is logged in."""
        website = website or self.env.website
        return Domain(website.sale_product_domain()) & Domain("is_published", "=", True)

    # ------------------------------------------------------------------
    # Candidates
    # ------------------------------------------------------------------

    @api.model
    def _word_domain(self, word, vocabulary):
        domains = []
        for variant in {word, stem(word)}:
            domains += [
                afk_key_domain(self.env, "afk_search_key", variant),
                Domain("description_sale", "ilike", variant),
                Domain("description_ecommerce", "ilike", variant),
            ]
        value_ids = [
            value_id for value_id, value in vocabulary["values"].items()
            if any(word_matches(word, token) for token in value["tokens"])
        ]
        if value_ids:
            domains.append(Domain("attribute_line_ids.value_ids", "in", value_ids))
        return Domain.OR(domains)

    @api.model
    def _candidates(self, item, wish, vocabulary):
        domain = self._visible_products_domain()
        wanted = [
            Domain.AND([self._word_domain(word, vocabulary) for word in tokenize(phrase)])
            for phrase in item["phrases"] if tokenize(phrase)
        ]
        if item["category_ids"]:
            wanted.append(Domain("public_categ_ids", "child_of", item["category_ids"]))
        if wanted:
            domain &= Domain.OR(wanted)
        else:
            # No product named: narrow with the attributes, or take a look at everything.
            for role in ("colors", "materials", "brands", "sizes"):
                if item[role]:
                    domain &= Domain.OR([self._constraint_domain(role[:-1], value, vocabulary) for value in item[role]])
        order = {
            "price_asc": "list_price, id", "price_desc": "list_price desc, id",
            "newest": "publish_date desc, id desc",
        }.get(wish["sort"], "afk_units_sold desc, website_sequence, id")
        if not wanted and (wish["price_max"] or wish["price_min"]) and wish["sort"] == "relevance":
            order = "list_price, id"
        Template = self.env["product.template"]
        templates = Template.search(domain, limit=POOL, order=order)
        if len(templates) < POOL:
            return templates
        # Large catalogue: make sure the pool holds the products that fit the request.
        narrow = [domain & Domain.OR([self._constraint_domain(role[:-1], value, vocabulary) for value in item[role]])
                  for role in ("colors", "materials", "brands", "sizes") if item[role]]
        if narrow:
            templates = Template.search(Domain.AND(narrow), limit=POOL, order=order) | templates
        if wish["price_max"]:
            templates |= Template.search(domain, limit=POOL, order="list_price, id")
        if wish["price_min"]:
            templates |= Template.search(domain & Domain("list_price", ">=", wish["price_min"]), limit=POOL, order="list_price, id")
            templates |= Template.search(domain & Domain("list_price", ">", 0), limit=POOL, order="list_price desc, id")
        return templates

    @api.model
    def _constraint_domain(self, role, wanted, vocabulary):
        keys = canonical(role, wanted)
        value_ids = [
            value_id for value_id, value in vocabulary["values"].items()
            if value["role"] == role and keys & value["keys"]
        ]
        words = {word for key in keys for word in LEXICONS.get(role, {}).get(key, ()) or (key,)} | set(tokenize(wanted))
        return Domain.OR([Domain("attribute_line_ids.value_ids", "in", value_ids)] + [
            self._word_domain(word, vocabulary) for word in sorted(words)
        ])

    @api.model
    def _correct_phrase(self, phrase, vocabulary):
        """Fix typing mistakes ("cushon") with the words of the catalogue."""
        corrected = []
        for word in tokenize(phrase):
            if any(word_matches(word, known) for known in vocabulary["words"]):
                corrected.append(word)
                continue
            close = difflib.get_close_matches(word, vocabulary["words"], n=1, cutoff=0.78) if len(word) >= 4 else []
            corrected.append(close[0] if close else word)
        corrected = " ".join(corrected)
        return corrected if corrected != " ".join(tokenize(phrase)) else None

    @api.model
    def _drop_unknown_words(self, item, vocabulary):
        """Keep the words the catalogue knows; the others become features to check."""
        phrases, features = [], []
        for phrase in item["phrases"]:
            words = {word: any(word_matches(word, known) for known in vocabulary["words"]) for word in tokenize(phrase)}
            known = [word for word, found in words.items() if found]
            if known and len(known) < len(words):
                phrases.append(" ".join(known))
                features += [word for word, found in words.items() if not found]
        return {**item, "phrases": phrases, "features": item["features"] + features} if phrases else None

    # ------------------------------------------------------------------
    # Matching
    # ------------------------------------------------------------------

    @api.model
    def _document(self, template, vocabulary):
        """Words of a product, by field."""
        langs = [code for code, _name in self.env["res.lang"].get_installed()]
        categories, descriptions, tags = [], [], []
        for lang in langs:
            localized = template.with_context(lang=lang)
            categories += localized.public_categ_ids.parents_and_self.mapped("name")
            descriptions += [localized.description_sale, localized.description_ecommerce]
            tags += localized.product_tag_ids.filtered("visible_to_customers").mapped("name")
        ptavs = template.attribute_line_ids.product_template_value_ids.filtered("ptav_active")
        codes = template.product_variant_ids.mapped("default_code")
        return {
            "name": tokenize(template.afk_name_key) + tokenize(" ".join(filter(None, codes))),
            "category": tokenize(" ".join(filter(None, categories))),
            "tag": tokenize(" ".join(filter(None, tags))),
            "attribute": [
                token for ptav in ptavs
                for token in vocabulary["values"].get(ptav.product_attribute_value_id.id, {}).get("tokens", ())
            ],
            "description": tokenize(" ".join(str(text) for text in descriptions if text)),
            "ptavs": ptavs,
            "packs": self._pack_sizes(template),
        }

    @api.model
    def _pack_sizes(self, template):
        return pack_sizes(" ; ".join(filter(None, [template.with_context(lang="en_US").name, template.name,
                                                   template.description_sale])))

    @api.model
    def _word_score(self, word, document, synonyms):
        variants = [[word]] + [tokenize(synonym) for synonym in synonyms.get(word, ()) or synonyms.get(stem(word), ())]
        for field, score in (
            ("name", 100), ("tag", TAG_SCORE), ("category", CATEGORY_SCORE), ("attribute", 60), ("description", 40),
        ):
            if any(phrase_matches(variant, document[field]) for variant in variants):
                return score
        return 0

    @api.model
    def _relevance(self, item, template, document, synonyms):
        """0 to 100: how much the product is what the customer named (average, weakest word)."""
        best = (0, 0)
        for phrase in item["phrases"]:
            scores = [self._word_score(word, document, synonyms) for word in tokenize(phrase)]
            if scores and all(scores):
                best = max(best, (sum(scores) / len(scores), min(scores)))
        if item["category_ids"] and best[0] < 65:
            if set(template.public_categ_ids.parents_and_self.ids) & set(item["category_ids"]):
                best = (65, 65)
        if not item["phrases"] and not item["category_ids"]:
            best = (TAG_SCORE, TAG_SCORE)
        return best

    @api.model
    def _check_constraint(self, role, wanted, document, vocabulary):
        """(satisfied, value to select, close shade found) for one attribute requirement."""
        keys = set().union(*(canonical(role, value) for value in wanted))
        close_keys = {near for key in keys for near in NEAR_COLORS.get(key, ())} if role == "color" else set()
        close = None
        values = [
            (ptav, vocabulary["values"].get(ptav.product_attribute_value_id.id, {})) for ptav in document["ptavs"]
        ]
        values = [(ptav, value) for ptav, value in values if value.get("role") == role]
        for ptav, value in values:
            if keys & value["keys"]:
                return True, ptav, None
            if close_keys & value["keys"]:
                close = close or ptav
        if values and role in ("color", "size"):
            # The product has a list of colours: a word in its description proves nothing.
            return False, None, close
        tokens = document["name"] + document["description"]
        words = {word for key in keys for word in LEXICONS.get(role, {}).get(key, ()) or (key,)}
        found = any(phrase_matches(tokenize(word), tokens) for word in words)
        return found, None, close

    @api.model
    def _evaluate(self, item, template, vocabulary, synonyms):
        """How a product answers one requested item, or None when it is something else."""
        document = self._document(template, vocabulary)
        relevance, weakest = self._relevance(item, template, document, synonyms)
        if not relevance:
            return None
        ptavs, issues, distance = self.env["product.template.attribute.value"], [], 0
        for role in ("color", "size", "material", "brand"):
            wanted = item[f"{role}s"]
            if not wanted:
                continue
            satisfied, ptav, close = self._check_constraint(role, wanted, document, vocabulary)
            if satisfied:
                ptavs |= ptav or ptavs.browse()
                continue
            issues.append(role)
            distance += 1 if close else 3
            ptavs |= close or ptavs.browse()
        everything = [token for field in ("name", "category", "attribute", "tag", "description") for token in document[field]]
        for feature in item["features"]:
            if not phrase_matches(tokenize(feature), everything):
                issues.append("feature")
                distance += 2
        if item["pack_size"] and item["pack_size"] not in document["packs"]:
            issues.append("pack")
            distance += 2
        uses = sum(phrase_matches(tokenize(use), everything) for use in item["uses"])
        return {
            "template": template, "relevance": relevance, "weakest": weakest, "ptavs": ptavs,
            "issues": issues, "distance": distance, "uses": uses,
        }

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    @api.model
    def _search_item(self, item, wish, threshold=30, limit=24):
        """Search one requested item.

        :return: ``{"exact": [entry], "alternatives": [entry], "known": bool, "corrected": str|None}``
            where an entry is ``{"template_id", "ptav_ids", "product_id", "issues", "price"}``
        """
        if not item["phrases"] and not item["category_ids"] and item["uses"]:
            # "something for Ramadan": the use is all there is to go by.
            item = {**item, "phrases": item["uses"], "uses": [], "broad": True}
        vocabulary = self._vocabulary()
        synonyms = self.env["afkary.search.synonym"]._get_synonym_map()
        templates = self._candidates(item, wish, vocabulary)
        corrected = None
        if not templates and item["phrases"]:
            fixed = [self._correct_phrase(phrase, vocabulary) for phrase in item["phrases"]]
            if corrected := next(filter(None, fixed), None):
                item = {**item, "phrases": [new or old for new, old in zip(fixed, item["phrases"])]}
                templates = self._candidates(item, wish, vocabulary)
        if not templates and (simpler := self._drop_unknown_words(item, vocabulary)):
            # "velvety drawer": show the drawers, saying they may not be velvety.
            item = simpler
            templates = self._candidates(item, wish, vocabulary)

        matches = [match for template in templates if (match := self._evaluate(item, template, vocabulary, synonyms))]
        matches = [match for match in matches if match["relevance"] >= threshold]
        if not item["broad"] and any(match["weakest"] >= NAME_SCORE for match in matches):
            # "vase": the other products of the category Vases & Vessels are not vases.
            for match in matches:
                if match["weakest"] < TAG_SCORE:
                    match["issues"].append("related")
                    match["distance"] += 4
        self._check_prices(matches, wish)
        for match in matches:
            sold_out = match["template"]._is_sold_out()
            match["sold_out"] = sold_out
            if wish["in_stock"] and sold_out:
                match["issues"].append("stock")
                match["distance"] += 3

        popularity = self._templates(matches)._afk_popularity()
        self._sort(matches, item, wish, popularity)
        exact, alternatives = [], []
        for match in matches:
            if match["issues"]:
                alternatives.append(match)
            elif len(exact) < limit:
                entry = self._make_entry(match, item, wish)
                if entry["issues"]:  # e.g. the olive one exists, but costs more
                    alternatives.append({**match, "issues": entry["issues"], "distance": match["distance"] + 3})
                else:
                    exact.append(entry)
        alternatives.sort(key=lambda match: match["distance"])
        return {
            "exact": exact,
            "alternatives": [
                self._make_entry(match, item, wish) for match in alternatives[:limit if not exact else 4]
            ],
            "known": bool(matches),
            "corrected": corrected if matches else None,
        }

    @api.model
    def _check_prices(self, matches, wish):
        """First price check on whole products, with the customer's own prices."""
        templates = self._templates(matches)
        prices = self._batch_prices(templates)
        for match in matches:
            values = prices[match["template"].id]
            match["price"] = values["price_reduce"]
            self._check_price(match, wish, values["price_reduce"])
            if wish["on_sale"] and not values.get("base_price"):
                match["issues"].append("sale")
                match["distance"] += 3

    @api.model
    def _templates(self, matches):
        return self.env["product.template"].browse([match["template"].id for match in matches])

    @api.model
    def _batch_prices(self, templates):
        return templates._get_sales_prices(request.pricelist, request.fiscal_position, self.env.website)

    @api.model
    def _check_price(self, match, wish, price):
        compare = self.env.website.currency_id.compare_amounts
        if wish["price_max"] and compare(price, wish["price_max"]) > 0:
            match["issues"].append("price_max")
            match["distance"] += 2 + min(price / wish["price_max"], 10)
        elif wish["price_min"] and compare(price, wish["price_min"]) < 0:
            match["issues"].append("price_min")
            match["distance"] += 3 - price / wish["price_min"]  # the nearest price first

    @api.model
    def _sort(self, matches, item, wish, popularity):
        def popular(match):
            return -popularity.get(match["template"].id, 0.0)

        # "above 5 KD" starts at 5 KD, and so does a budget given without naming a product.
        named = item["phrases"] or item["category_ids"]
        by_price = wish["price_min"] or (wish["price_max"] and not named)
        # `matches` follows the order of the candidate search, kept for equal keys.
        keys = {
            "price_asc": lambda m: m["price"],
            "price_desc": lambda m: -m["price"],
            "best_selling": popular,
            "newest": lambda m: -(m["template"].publish_date or fields.Datetime.now()).timestamp(),
            "rating": lambda m: -m["template"].sudo().rating_avg,
        }
        matches.sort(key=keys.get(
            wish["sort"], lambda m: (m["sold_out"], -m["relevance"] - 5 * m["uses"], m["price"] if by_price else popular(m))))

    @api.model
    def _make_entry(self, match, item, wish):
        """Settle the variant, then check its own price (variants may cost more)."""
        template, issues = match["template"], list(match["issues"])
        quantity = item["quantity"]
        if item["people"] and not quantity:
            # One each, counting the pieces of a set.
            quantity = math.ceil(item["people"] / max(self._pack_sizes(template), default=1))
        combination = template._get_first_available_combination(match["ptavs"])
        if not combination and match["ptavs"]:
            combination = template._get_first_available_combination()
            issues.append("combination")
        info = template._get_combination_info(combination, add_qty=quantity or 1)
        if not {"price_max", "price_min"} & set(issues):
            check = {"issues": issues, "distance": 0}
            self._check_price(check, wish, info["price"])
        return {
            "template_id": template.id, "product_id": info["product_id"], "ptav_ids": combination.ids,
            "issues": issues, "price": info["price"], "quantity": quantity,
        }

    @api.model
    def _entry(self, template, quantity=None):
        combination = template._get_first_available_combination()
        info = template._get_combination_info(combination)
        return {
            "template_id": template.id, "product_id": info["product_id"], "ptav_ids": combination.ids,
            "issues": [], "price": info["price"], "quantity": quantity,
        }

    @api.model
    def _live_price(self, entry):
        template = self.env["product.template"].browse(entry["template_id"])
        combination = self.env["product.template.attribute.value"].browse(entry["ptav_ids"]).exists()
        return template._get_combination_info(combination)["price"]

    @api.model
    def _with_values(self, entry, item):
        """The same product in the colour, size or material asked for, and what it lacks."""
        template, vocabulary = self.env["product.template"].browse(entry["template_id"]), self._vocabulary()
        document = self._document(template, vocabulary)
        ptavs, missing = self.env["product.template.attribute.value"], []
        for role in ("color", "size", "material"):
            if item[f"{role}s"]:
                satisfied, ptav, _close = self._check_constraint(role, item[f"{role}s"], document, vocabulary)
                ptavs |= ptav or ptavs.browse()
                if not satisfied:
                    missing += item[f"{role}s"]
        # Keep the other choices already made.
        kept = ptavs.browse(entry["ptav_ids"]).exists().filtered(
            lambda p: p.attribute_line_id not in ptavs.attribute_line_id)
        combination = template._get_first_available_combination(ptavs | kept) or template._get_first_available_combination(ptavs)
        if missing or not combination:
            return entry, missing or ptavs.mapped("name")
        info = template._get_combination_info(combination)
        return {**entry, "ptav_ids": combination.ids, "product_id": info["product_id"], "price": info["price"]}, []

    # ------------------------------------------------------------------
    # Recommendations
    # ------------------------------------------------------------------

    @api.model
    def _keep_visible(self, templates, wish=None, exclude=(), limit=4):
        """Filter related products on visibility, stock and budget, keeping their order."""
        visible = set(self.env["product.template"].search(
            self._visible_products_domain() & Domain("id", "in", templates.ids)).ids)
        kept = self.env["product.template"].browse([
            t.id for t in templates if t.id in visible and t.id not in exclude and not t._is_sold_out()])
        if wish and (wish["price_max"] or wish["price_min"]):
            prices, compare = self._batch_prices(kept), self.env.website.currency_id.compare_amounts
            kept = kept.filtered(lambda t: (
                (not wish["price_max"] or compare(prices[t.id]["price_reduce"], wish["price_max"]) <= 0)
                and (not wish["price_min"] or compare(prices[t.id]["price_reduce"], wish["price_min"]) >= 0)
            ))
        return kept[:limit]

    @api.model
    def _bought_together(self, templates):
        """Products of the same confirmed orders over a year, in at least two of them."""
        Line = self.env["sale.order.line"].sudo()
        since = fields.Datetime.now() - timedelta(days=365)
        confirmed = Domain("order_id.state", "=", "sale") & Domain("order_id.date_order", ">=", since)
        orders = Line.search(
            confirmed & Domain("product_id.product_tmpl_id", "in", templates.ids), order="id desc", limit=2000).order_id
        groups = Line._read_group(
            confirmed & Domain("order_id", "in", orders.ids) & Domain("product_id.product_tmpl_id", "not in", templates.ids),
            ["product_id"], ["order_id:count_distinct"],
        )
        counts = {}
        for product, count in groups:
            counts[product.product_tmpl_id.id] = max(count, counts.get(product.product_tmpl_id.id, 0))
        ranked = sorted((-count, template_id) for template_id, count in counts.items() if count >= 2)
        return self.env["product.template"].browse([template_id for _count, template_id in ranked])

    @api.model
    def _accessories(self, templates):
        templates = templates.sudo()
        return (templates.accessory_product_ids.product_tmpl_id | templates.optional_product_ids).with_env(self.env)

    @api.model
    def _similar(self, template):
        """Chosen alternatives first, then the products sharing the most with this one."""
        chosen = template.sudo().alternative_product_ids.with_env(self.env)
        domain = self._visible_products_domain() & Domain("id", "!=", template.id) & Domain.OR([
            Domain("public_categ_ids", "in", template.public_categ_ids.ids),
            Domain("product_tag_ids", "in", template.product_tag_ids.filtered("visible_to_customers").ids),
            Domain("attribute_line_ids.value_ids", "in", template.attribute_line_ids.value_ids.ids),
        ])
        others = self.env["product.template"].search(domain, limit=POOL) - chosen
        name = {stem(token) for token in tokenize(template.afk_name_key) if len(token) > 2}
        prices = self._batch_prices(others | template)
        price = prices[template.id]["price_reduce"]

        def closeness(other):
            same = 4 * len(other.public_categ_ids & template.public_categ_ids)
            same += 3 * len(name & {stem(token) for token in tokenize(other.afk_name_key)})
            same += len(other.attribute_line_ids.value_ids & template.attribute_line_ids.value_ids)
            same += len(other.product_tag_ids & template.product_tag_ids)
            gap = abs(prices[other.id]["price_reduce"] - price) / (price or 1)
            return (-same, gap, other.id)

        # One shared tag or colour is not enough to call two products similar.
        others = others.filtered(lambda other: closeness(other)[0] <= -3)
        return chosen + others.sorted(closeness)

    @api.model
    def _best_sellers(self, limit=8):
        templates = self.env["product.template"].search(
            self._visible_products_domain(), limit=limit * 3, order="afk_units_sold desc, website_sequence, id")
        sold = templates._afk_popularity()
        return templates.filtered(lambda template: sold.get(template.id))

    # ------------------------------------------------------------------
    # Cards
    # ------------------------------------------------------------------

    @api.model
    def _issue_label(self, issue, template, vocabulary):
        _ = self.env._
        if issue in ("color", "size", "material", "brand"):
            names = [
                ptav.name for ptav in template.attribute_line_ids.product_template_value_ids
                if ptav.ptav_active and vocabulary["values"].get(ptav.product_attribute_value_id.id, {}).get("role") == issue
            ]
            if names:
                return _("Comes in: %s", ", ".join(names[:5]))
        return {
            "color": _("Different colour"), "size": _("Different size"), "material": _("Different material"),
            "brand": _("Different brand"), "feature": _("Not exactly as described"),
            "pack": _("Different pack size"), "price_max": _("Above your budget"),
            "price_min": _("Below your price range"), "stock": _("Out of stock"), "sale": _("Not on sale"),
            "combination": _("This combination is not available"), "related": _("Related product"),
        }[issue]

    @api.model
    def _card(self, entry):
        """Everything shown about a product, read from Odoo now. None if it is gone."""
        template = self.env["product.template"].search(
            self._visible_products_domain() & Domain("id", "=", entry["template_id"]))
        if not template:
            return None
        website, vocabulary = self.env.website, self._vocabulary()
        combination = self.env["product.template.attribute.value"].browse(entry["ptav_ids"]).exists()
        combination = combination.filtered(lambda ptav: ptav.product_tmpl_id == template)
        info = template._get_combination_info(combination, add_qty=entry.get("quantity") or 1)
        product = self.env["product.product"].browse(info["product_id"])
        record = product or template
        currency = info["currency"]

        sold_out = product._is_sold_out() if product else template._is_sold_out()
        stock = {"state": "available", "label": self.env._("Available")}
        if sold_out:
            stock = {"state": "out", "label": self.env._("Out of stock")}
        elif product.is_storable:
            quantity = website._get_product_available_qty(product.sudo())
            if quantity <= 0:
                stock["label"] = self.env._("Available to order")
            elif product.show_availability and quantity <= product.available_threshold:
                stock = {"state": "low", "label": self.env._("Only %s left", int(quantity))}
            else:
                stock = {"state": "in", "label": self.env._("In stock")}

        old_price = info["list_price"] if info["has_discounted_price"] else info.get("compare_list_price")
        # Values that make the variant; single-value lines say nothing new.
        variant = combination.filtered(lambda ptav: len(ptav.attribute_line_id.value_ids) > 1)
        needs_page = template.type == "combo" or any(ptav.is_custom for ptav in combination)
        brand = next((
            ptav.name for ptav in combination
            if vocabulary["values"].get(ptav.product_attribute_value_id.id, {}).get("role") == "brand"), "")
        rating = template.sudo()
        url = self.env["ir.http"]._url_for(record.website_url)
        return {
            "template_id": template.id,
            "product_id": product.id or None,
            "ptav_ids": combination.filtered(lambda p: p.attribute_id.create_variant != "no_variant").ids,
            "no_variant_ids": combination.filtered(lambda p: p.attribute_id.create_variant == "no_variant").ids,
            "name": template.name,
            "variant": ", ".join(variant.mapped("name")),
            "category": template.public_categ_ids[:1].name or "",
            "brand": brand,
            "url": url,
            "image": website.image_url(record, "image_512"),
            "price": "" if info["hide_price"] else format_amount(self.env, info["price"], currency),
            "old_price": format_amount(self.env, old_price, currency) if old_price and old_price > info["price"] else "",
            "rating": round(rating.rating_avg, 1) if rating.rating_count else 0,
            "rating_count": rating.rating_count,
            "stock": stock,
            "quantity": entry.get("quantity") or 1,
            "can_add": bool(
                not needs_page and not sold_out and not info["prevent_sale"]
                and template._website_show_quick_add(product) and (product or combination)),
            "notes": [self._issue_label(issue, template, vocabulary) for issue in dict.fromkeys(entry["issues"])][:2],
        }

    @api.model
    def _comparison(self, cards):
        """Rows of a comparison table: what Odoo knows about each product."""
        templates = [self.env["product.template"].browse(card["template_id"]) for card in cards]
        rows = [
            (self.env._("Price"), [card["price"] for card in cards]),
            (self.env._("Availability"), [card["stock"]["label"] for card in cards]),
            (self.env._("Category"), [card["category"] for card in cards]),
            (self.env._("Rating"), [f"{card['rating']} / 5" if card["rating_count"] else "" for card in cards]),
        ]
        names = {}
        for index, template in enumerate(templates):
            for line in template.attribute_line_ids:
                label = line.attribute_id.name
                names.setdefault(label, [""] * len(cards))[index] = ", ".join(line.value_ids.mapped("name"))
        rows += names.items()
        rows.append((self.env._("Description"), [(t.description_sale or "")[:160] for t in templates]))
        return [{"label": label, "values": [value or "–" for value in values]} for label, values in rows if any(values)]
