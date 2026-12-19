"""Visual search: a photo in, real products of this website out.

1. ``_analyze``: the image model turns the photo into a vector and says what it
   sees (kind of object, colour, material, shape). These are visual
   observations, shown as such, never as product specifications.
2. ``_candidates``: the vector is compared with every indexed product image.
   A product is kept when it both looks like the photo and is the same kind of
   object (its image, name and category agree with what the photo shows).
3. ``_results``: the customer's words ("in black, under 3 KWD") and filters
   are applied with Odoo's own data: attribute values, prices of the
   customer's pricelist, stock. Cards are read from Odoo at that moment.
"""

import re

from odoo import api, models
from odoo.http import request

from odoo.addons.afkary_ai_product_finder.tools.intent import new_intent
from odoo.addons.afkary_ai_product_finder.tools.lexicon import canonical
from odoo.addons.afkary_ai_product_finder.tools.rules import parse
from odoo.addons.afkary_smart_search.tools import normalize_text

from ..tools import clip, images, vocabulary
from .visual_index import softmax

PAGE_SIZE = 8
MIN_AGREEMENT = 0.40  # same kind of object as the photo (0 to 1)
MIN_SIMILARITY = 0.55  # raw visual similarity under which nothing is "similar"
MIN_COVERAGE = 0.35  # share of the photo's likely kinds of objects that the shop sells
AGREEMENT_WEIGHT = 0.30
EXACT_MARGIN = 0.03  # "the same product": as close as the closest one, not merely very close
TYPE_CONFIDENCE = 0.25
MATERIAL_CONFIDENCE = 0.40
STYLE_CONFIDENCE = 0.30

_CHEAPER = re.compile(r"\b(?:cheaper|less expensive|lower price[sd]?|more affordable)\b|(?<!\w)(?:ارخص|اقل سعرا?)(?!\w)")
_OTHER_COLOR = re.compile(
    r"\b(?:another|other|different) colou?rs?\b|(?<!\w)(?:بلون|لون|الوان|بالوان) (?:اخر|اخري|ثاني|ثانيه|مختلف|مختلفه)(?!\w)")
_SAME_BRAND = re.compile(
    r"\b(?:same|this) (?:brand|make|maker|manufacturer)\b|(?<!\w)(?:نفس|ذات) (?:ال)?(?:ماركه|علامه التجاريه|علامه|شركه)(?!\w)")


class AfkaryVisualEngine(models.AbstractModel):
    _name = "afkary.visual.engine"
    _description = "Visual search: search engine"

    # ------------------------------------------------------------------
    # 1. What the photo shows
    # ------------------------------------------------------------------

    @api.model
    def _analyze(self, image):
        """Vector and visual observations of a customer's photo (a PIL image)."""
        Index = self.env["afkary.visual.index"]
        vector = Index._clip().encode_images([image])[0]
        vectors = Index._vectors()
        labels = vectors["labels"]

        def ranked(kind):
            group = labels[kind]
            scores = softmax(group["matrix"] @ vector)
            return sorted(zip(group["keys"], scores.tolist()), key=lambda pair: -pair[1])

        types = ranked("type")
        sold = dict(zip(labels["type"]["keys"], vectors["sold"].tolist()))
        # A kind of object counts as sold when some product is mainly that.
        coverage = sum(probability * min(sold.get(key, 0) / 0.3, 1.0) for key, probability in types)
        top_type, top_probability = types[0]
        materials, styles = ranked("material"), ranked("style")
        return {
            "vector": vector,
            "type_probabilities": softmax(labels["type"]["matrix"] @ vector),
            "types": [(key, round(p, 3)) for key, p in types[:5]],
            "type": top_type if top_probability >= TYPE_CONFIDENCE else "",
            "colors": images.dominant_colors(image, vocabulary.PALETTE),
            "material": materials[0][0] if materials[0][1] >= MATERIAL_CONFIDENCE else "",
            "styles": [key for key, p in styles[:2] if p >= STYLE_CONFIDENCE],
            "coverage": round(coverage, 3),
            "unrelated": top_type in vocabulary.NEGATIVE_TYPES and top_probability >= 0.5,
        }

    # ------------------------------------------------------------------
    # 2. Products that look like it
    # ------------------------------------------------------------------

    @api.model
    def _visible_template_ids(self):
        finder = self.env["afkary.ai.finder"]
        return set(self.env["product.template"].search(finder._visible_products_domain()).ids)

    @api.model
    def _candidates(self, analysis, hints=None):
        """Products of this website that match the photo, best first.

        :param hints: what a cloud AI provider read in the photo, if any
        :return: list of dicts: template, variant and attribute values of the
            closest image, similarity, agreement, score (0-100), exact
        """
        np = clip.np
        hints = hints or {}
        website = self.env.website.sudo()
        vectors = self.env["afkary.visual.index"]._vectors()
        if not vectors["count"]:
            return []
        similarity = vectors["images"] @ analysis["vector"]
        agreement = np.sqrt(vectors["profile"] * analysis["type_probabilities"]).sum(axis=1)
        combined = similarity + AGREEMENT_WEIGHT * agreement
        hinted = set(hints.get("category_ids") or [])
        if hinted:
            boost = np.array([
                0.05 if hinted & set(vectors["categories"].get(t, ())) else 0.0 for t in vectors["template_ids"]])
            combined = combined + boost
        color = (hints.get("colors") or analysis["colors"] or [""])[0]
        if color:
            combined = combined + 0.02 * np.array([c == color for c in vectors["colors"]])

        visible = self._visible_template_ids()
        exact_similarity = website.afk_vs_exact_similarity / 100
        trusted = analysis["coverage"] >= MIN_COVERAGE and not analysis["unrelated"]
        if hints.get("is_product") is False:
            trusted = False
        elif hints.get("is_product") and hinted:
            trusted = True  # the provider recognised a product of the shop's categories
        best = {}
        for index in np.argsort(-combined):
            template_id = int(vectors["template_ids"][index])
            if template_id in visible and template_id not in best:
                best[template_id] = index
        candidates = []
        closest = max((float(similarity[index]) for index in best.values()), default=0.0)
        for template_id, index in best.items():
            sim, agree = float(similarity[index]), float(agreement[index])
            score = round(100 * min(max(0.55 * (sim - 0.5) / 0.4 + 0.45 * agree, 0.0), 1.0))
            # Other products sharing a photo with it (a chair shown with its desk) look very close too.
            exact = sim >= exact_similarity and sim >= closest - EXACT_MARGIN
            if not exact and not (
                trusted and agree >= MIN_AGREEMENT and sim >= MIN_SIMILARITY and score >= website.afk_vs_min_score):
                continue
            candidates.append({
                "row": int(index),
                "template_id": template_id,
                "product_id": vectors["product_ids"][index],
                "ptav_ids": vectors["ptav_ids"][index],
                "similarity": round(sim, 4),
                "agreement": round(agree, 4),
                "rank": round(float(combined[index]), 4),
                "score": max(score, 90) if exact else score,
                "exact": exact,
                "color": vectors["colors"][index],
            })
            if len(candidates) >= website.afk_vs_max_results:
                break
        return candidates

    @api.model
    def _refine_type(self, analysis, candidates):
        """When the photo is close to a product, what that product is (its image, name and
        category in Odoo) helps to name what the photo shows."""
        if not candidates or candidates[0]["similarity"] < 0.8:
            return
        vectors = self.env["afkary.visual.index"]._vectors()
        row = candidates[0]["row"]
        if row >= vectors["count"]:
            return
        blended = 0.5 * analysis["type_probabilities"] + 0.5 * vectors["profile"][row]
        keys = vectors["labels"]["type"]["keys"]
        order = blended.argsort()[::-1]
        analysis["type"] = keys[order[0]] if blended[order[0]] >= TYPE_CONFIDENCE else analysis["type"]
        analysis["types"] = [(keys[i], round(float(blended[i]), 3)) for i in order[:5]]

    @api.model
    def _closest_category(self, analysis, candidates):
        """The shop category the photo belongs to: most frequent among the best matches."""
        counts = {}
        for rank, candidate in enumerate(candidates[:5]):
            template = self.env["product.template"].browse(candidate["template_id"])
            for category in template.public_categ_ids:
                counts[category.id] = counts.get(category.id, 0) + 5 - rank
        if counts:
            return max(counts, key=counts.get)
        return False

    # ------------------------------------------------------------------
    # 3. The customer's words
    # ------------------------------------------------------------------

    @api.model
    def _wish(self, message, hints=None):
        """What the customer added in words, with the AI finder's English and Arabic rules."""
        wish = new_intent()
        wish.update(colors=[], materials=[], brands=[], phrases=[], cheaper=False, other_color=False, same_brand=False)
        text = normalize_text(message or "")
        if text:
            for key, pattern in (("cheaper", _CHEAPER), ("other_color", _OTHER_COLOR), ("same_brand", _SAME_BRAND)):
                if pattern.search(text):
                    wish[key] = True
                    text = pattern.sub(" ", text)
            finder = self.env["afkary.ai.finder"]
            vocabulary_ = finder._vocabulary()
            brands = {
                token for value in vocabulary_["values"].values() if value["role"] == "brand"
                for token in value["tokens"]}
            parsed = parse(text, brands=brands)
            for key in ("price_min", "price_max", "in_stock", "on_sale", "sort"):
                wish[key] = parsed.get(key) or wish[key]
            for item in parsed.get("items", []):
                wish["colors"] += item["colors"]
                wish["materials"] += item["materials"]
                wish["brands"] += item["brands"]
                wish["phrases"] += item["phrases"]
        for key in ("colors", "materials", "brands", "phrases"):
            wish[key] += (hints or {}).get(f"wish_{key}") or []
        for key in ("price_min", "price_max"):
            wish[key] = (hints or {}).get(f"wish_{key}") or wish[key]
        for key in ("cheaper", "other_color", "same_brand", "in_stock", "on_sale"):
            wish[key] = wish[key] or bool((hints or {}).get(f"wish_{key}"))
        for key in ("colors", "materials", "brands", "phrases"):
            wish[key] = list(dict.fromkeys(wish[key]))[:6]
        return wish

    # ------------------------------------------------------------------
    # Facts read from Odoo for each candidate
    # ------------------------------------------------------------------

    @api.model
    def _facts(self, candidates):
        """{template id: facts} with the customer's prices and the products' attribute values."""
        finder = self.env["afkary.ai.finder"]
        vocabulary_ = finder._vocabulary()
        templates = self.env["product.template"].browse([c["template_id"] for c in candidates])
        prices = finder._batch_prices(templates) if templates else {}
        seen_colors = {}
        index_rows = self.env["afkary.visual.index"].sudo().search_fetch(
            [("product_tmpl_id", "in", templates.ids), ("color", "!=", False)], ["product_tmpl_id", "color"])
        for row in index_rows:
            seen_colors.setdefault(row.product_tmpl_id.id, set()).add(row.color)
        facts = {}
        for template in templates:
            ptavs = template.attribute_line_ids.product_template_value_ids.filtered("ptav_active")
            colors, brands, attributes = {}, {}, {}
            for ptav in ptavs:
                value = vocabulary_["values"].get(ptav.product_attribute_value_id.id, {})
                role = value.get("role")
                if role == "color":
                    for key in value["keys"]:
                        colors.setdefault(key, ptav)
                elif role == "brand":
                    brands[ptav.product_attribute_value_id.id] = ptav
                else:
                    attributes.setdefault(ptav.attribute_id.id, {})[ptav.product_attribute_value_id.id] = ptav
            price = prices.get(template.id, {})
            facts[template.id] = {
                "template": template,
                "categories": template.public_categ_ids.ids,
                "colors": colors,  # from Odoo: these can be selected
                "seen_colors": seen_colors.get(template.id, set()),  # seen in its images
                "brands": brands,
                "attributes": attributes,
                "price": price.get("price_reduce", 0.0),
                "on_sale": bool(price.get("base_price")),
                "available": not template._is_sold_out(),
                "document": None,
            }
        return facts

    @api.model
    def _document(self, fact):
        if fact["document"] is None:
            finder = self.env["afkary.ai.finder"]
            fact["document"] = finder._document(fact["template"], finder._vocabulary())
        return fact["document"]

    # ------------------------------------------------------------------
    # Results shown to the customer
    # ------------------------------------------------------------------

    @api.model
    def _apply_wish(self, entries, facts, wish, analysis):
        """Keep what the customer asked for in words. Returns (entries, unmet wishes)."""
        finder = self.env["afkary.ai.finder"]
        compare = self.env.website.currency_id.compare_amounts
        vocabulary_ = finder._vocabulary()
        reference = entries[0] if entries else None
        unmet = []

        def keep(test, label):
            nonlocal entries
            kept = [entry for entry in entries if test(entry)]
            if kept or not entries:
                entries = kept
            else:
                unmet.append(label)  # nothing fits: say so and show the closest anyway

        if wish["price_max"]:
            keep(lambda e: compare(facts[e["template_id"]]["price"], wish["price_max"]) <= 0, "price_max")
        if wish["price_min"]:
            keep(lambda e: compare(facts[e["template_id"]]["price"], wish["price_min"]) >= 0, "price_min")
        if wish["in_stock"]:
            keep(lambda e: facts[e["template_id"]]["available"], "in_stock")
        if wish["on_sale"]:
            keep(lambda e: facts[e["template_id"]]["on_sale"], "on_sale")
        if wish["cheaper"] and reference:
            limit = facts[reference["template_id"]]["price"]
            keep(lambda e: e is not reference and compare(facts[e["template_id"]]["price"], limit) < 0, "cheaper")
        if wish["same_brand"] and reference:
            brands = set(facts[reference["template_id"]]["brands"])
            keep(lambda e: brands & set(facts[e["template_id"]]["brands"]), "same_brand")
        for role in ("color", "material", "brand"):
            wanted = wish[f"{role}s"]
            if not wanted:
                continue
            keys = set().union(*(canonical(role, value) for value in wanted))

            def matches(entry, role=role, wanted=wanted, keys=keys):
                fact = facts[entry["template_id"]]
                if role == "color":
                    ptav = next((fact["colors"][key] for key in keys if key in fact["colors"]), None)
                    if ptav:
                        entry["select"] = [*entry.get("select", []), ptav.id]
                        return True
                    return not fact["colors"] and bool(keys & fact["seen_colors"])
                satisfied, ptav, _close = finder._check_constraint(role, wanted, self._document(fact), vocabulary_)
                if ptav:
                    entry["select"] = [*entry.get("select", []), ptav.id]
                return satisfied

            keep(matches, role)
        if wish["other_color"]:
            seen = set(analysis.get("colors", [])[:1])

            def other(entry):
                fact = facts[entry["template_id"]]
                others = [ptav for key, ptav in fact["colors"].items() if key not in seen]
                if others:
                    entry["select"] = [*entry.get("select", []), others[0].id]
                    return True
                return bool(fact["seen_colors"] - seen) and not (fact["seen_colors"] & seen)

            keep(other, "other_color")
        if wish["phrases"]:
            item = {"phrases": wish["phrases"], "category_ids": []}
            for entry in entries:
                relevance, _weakest = finder._relevance(item, facts[entry["template_id"]]["template"],
                                                        self._document(facts[entry["template_id"]]), {})
                entry["rank"] += relevance / 1000  # a product named as typed comes first among equals
        sorts = {
            "price_asc": lambda e: facts[e["template_id"]]["price"],
            "price_desc": lambda e: -facts[e["template_id"]]["price"],
            "rating": lambda e: -facts[e["template_id"]]["template"].sudo().rating_avg,
        }
        if wish["sort"] in sorts:
            entries.sort(key=sorts[wish["sort"]])
        elif wish["phrases"]:
            entries.sort(key=lambda e: (not e["exact"], -e["rank"]))
        return entries, unmet

    @api.model
    def _apply_filters(self, entries, facts, filters):
        compare = self.env.website.currency_id.compare_amounts
        if ids := set(filters.get("categories") or []):
            entries = [e for e in entries if ids & set(self.env["product.public.category"].browse(
                facts[e["template_id"]]["categories"]).parents_and_self.ids)]
        if ids := set(filters.get("brands") or []):
            entries = [e for e in entries if ids & set(facts[e["template_id"]]["brands"])]
        if keys := set(filters.get("colors") or []):
            kept = []
            for entry in entries:
                fact = facts[entry["template_id"]]
                ptav = next((fact["colors"][key] for key in keys if key in fact["colors"]), None)
                if ptav:
                    kept.append({**entry, "select": [*entry.get("select", []), ptav.id]})
                elif not fact["colors"] and keys & fact["seen_colors"]:
                    kept.append(entry)
            entries = kept
        if ids := set(filters.get("attributes") or []):
            by_attribute = {}
            for value in self.env["product.attribute.value"].browse(ids).exists():
                by_attribute.setdefault(value.attribute_id.id, set()).add(value.id)
            kept = []
            for entry in entries:
                fact, select = facts[entry["template_id"]], []
                for attribute_id, values in by_attribute.items():
                    found = [ptav for value_id, ptav in fact["attributes"].get(attribute_id, {}).items() if value_id in values]
                    if not found:
                        break
                    select.append(found[0].id)
                else:
                    kept.append({**entry, "select": [*entry.get("select", []), *select]})
            entries = kept
        if filters.get("price_min") not in (None, ""):
            entries = [e for e in entries if compare(facts[e["template_id"]]["price"], float(filters["price_min"])) >= 0]
        if filters.get("price_max") not in (None, ""):
            entries = [e for e in entries if compare(facts[e["template_id"]]["price"], float(filters["price_max"])) <= 0]
        if filters.get("in_stock"):
            entries = [e for e in entries if facts[e["template_id"]]["available"]]
        return entries

    @api.model
    def _facets(self, entries, facts):
        """Filter choices made from the products found, with their counts."""
        lang = self.env.lang
        categories, brands, colors, attributes = {}, {}, {}, {}
        prices = [facts[e["template_id"]]["price"] for e in entries]
        for entry in entries:
            fact = facts[entry["template_id"]]
            for category in self.env["product.public.category"].browse(fact["categories"]):
                categories.setdefault(category, set()).add(entry["template_id"])
            for value_id, ptav in fact["brands"].items():
                brands.setdefault((value_id, ptav.name), set()).add(entry["template_id"])
            keys = set(fact["colors"]) or fact["seen_colors"]
            for key in keys:
                ptav = fact["colors"].get(key)
                colors.setdefault(key, {"names": set(), "html": set(), "ids": set()})
                colors[key]["ids"].add(entry["template_id"])
                if ptav:
                    colors[key]["names"].add(ptav.name)
                    if ptav.html_color:
                        colors[key]["html"].add(ptav.html_color)
            for attribute_id, values in fact["attributes"].items():
                for value_id, ptav in values.items():
                    group = attributes.setdefault(attribute_id, {"name": ptav.attribute_id.name, "values": {}})
                    group["values"].setdefault((value_id, ptav.name), set()).add(entry["template_id"])
        currency = self.env.website.currency_id
        return {
            "categories": sorted(
                ({"id": c.id, "name": c.name, "count": len(ids)} for c, ids in categories.items()),
                key=lambda f: (-f["count"], f["name"]))[:12],
            "brands": sorted(
                ({"id": key[0], "name": key[1], "count": len(ids)} for key, ids in brands.items()),
                key=lambda f: (-f["count"], f["name"]))[:12],
            "colors": sorted((
                {"key": key, "count": len(values["ids"]),
                 "name": vocabulary.label("color", key, lang) or min(values["names"], default=key.title()),
                 "html": min(values["html"], default=vocabulary.COLOR_HEX.get(key, ""))}
                for key, values in colors.items()), key=lambda f: (-f["count"], f["name"]))[:16],
            "attributes": [
                {"id": attribute_id, "name": group["name"], "values": sorted(
                    ({"id": key[0], "name": key[1], "count": len(ids)} for key, ids in group["values"].items()),
                    key=lambda f: f["name"])[:12]}
                for attribute_id, group in attributes.items() if len(group["values"]) > 1][:6],
            "price": {
                "min": currency.round(min(prices)) if prices else 0,
                "max": currency.round(max(prices)) if prices else 0,
                "symbol": currency.symbol, "position": currency.position,
            },
            "available": sum(facts[e["template_id"]]["available"] for e in entries),
        }

    @api.model
    def _card(self, entry, fact):
        """The product as the shop shows it now, in the variant that matches best."""
        finder = self.env["afkary.ai.finder"]
        template = fact["template"]
        Ptav = self.env["product.template.attribute.value"]
        wanted = Ptav.browse(entry.get("select", [])).exists().filtered(lambda p: p.product_tmpl_id == template)
        seen = Ptav.browse(entry["ptav_ids"]).exists().filtered(lambda p: p.product_tmpl_id == template)
        if entry["product_id"] and not wanted:
            seen |= self.env["product.product"].browse(entry["product_id"]).product_template_attribute_value_ids
        combination = (
            template._get_first_available_combination(wanted | seen.filtered(lambda p: p.attribute_line_id not in wanted.attribute_line_id))
            or template._get_first_available_combination(wanted)
            or template._get_first_available_combination())
        card = finder._card({
            "template_id": template.id, "product_id": None, "ptav_ids": combination.ids, "issues": [], "quantity": 1})
        if not card:
            return None
        _ = self.env._
        card.update(
            score=entry["score"],
            exact=entry["exact"],
            match_label=_("Looks identical") if entry["exact"] else (
                _("Very similar") if entry["score"] >= 75 else _("Similar")),
        )
        return card

    @api.model
    def _results(self, search, filters=None, offset=0, message=None, mode=None):
        """One page of results of a recorded search, with today's prices and stock."""
        filters = filters or {}
        analysis = search.analysis or {}
        candidates = [dict(c) for c in (search.candidates or [])]
        exact = [c for c in candidates if c["exact"]]
        notice = ""
        if (mode or search.mode) == "exact":
            if exact:
                candidates = exact + [c for c in candidates if not c["exact"]]
            elif candidates:
                notice = "no_exact"
        elif candidates and not exact:
            notice = "no_exact"
        message = search.message if message is None else message
        wish = self._wish(message, analysis.get("hints"))
        facts = self._facts(candidates)
        candidates = [c for c in candidates if c["template_id"] in facts]
        wished, unmet = self._apply_wish(candidates, facts, wish, analysis)
        facets = self._facets(wished, facts)
        filtered = self._apply_filters(wished, facts, filters)
        cards = []
        for entry in filtered[offset:offset + PAGE_SIZE]:
            if card := self._card(entry, facts[entry["template_id"]]):
                cards.append(card)
        if not candidates:
            notice = "unrelated" if analysis.get("unrelated") else "no_match"
        return {
            "cards": cards,
            "total": len(filtered),
            "offset": offset,
            "next_offset": offset + PAGE_SIZE if offset + PAGE_SIZE < len(filtered) else None,
            "facets": facets,
            "notice": notice,
            "unmet": unmet,
            "exact_count": len(exact),
        }

    # ------------------------------------------------------------------
    # A search from start to end
    # ------------------------------------------------------------------

    @api.model
    def _search(self, data, mode="similar", message="", source="upload", client=""):
        """Analyse an uploaded photo and record the search.

        :raise images.ImageRejected: when the photo cannot be used
        :return: the ``afkary.visual.search`` record
        """
        import secrets
        import time

        from .visual_provider import ProviderError

        start = time.monotonic()
        website = self.env.website
        image = images.load_upload(data, website.sudo().afk_vs_max_upload_mb * 1024 * 1024)
        quality = images.quality_issues(image)
        Search = self.env["afkary.visual.search"]
        message = Search._clean_message(" ".join((message or "").split()))
        analysis = self._analyze(image)
        hints, provider = None, "local"
        Provider = self.env["afkary.visual.provider"]
        if Provider._is_available(website):
            try:
                hints = Provider._describe(website, image, message)
                provider = "cloud"
            except ProviderError as error:
                Provider._pause(website, error.pause)
                provider = "cloud_failed"
        del image  # nothing of the photo is kept beyond this point
        candidates = self._candidates(analysis, hints)
        self._refine_type(analysis, candidates)
        category = self._closest_category(analysis, candidates)
        if not category and hints and hints["category_ids"]:
            category = hints["category_ids"][0]
        stored = {key: analysis[key] for key in ("types", "type", "colors", "material", "styles", "coverage", "unrelated")}
        stored.update(hints=hints, quality=quality)
        return Search.sudo().create({
            "token": secrets.token_urlsafe(24),
            "client_hash": Search._hash(client),
            "website_id": website.id,
            "lang": self.env.lang,
            "source": source if source in ("upload", "camera") else "upload",
            "mode": mode if mode in ("similar", "exact") else "similar",
            "message": message,
            "provider": provider,
            "product_type": analysis["type"] or False,
            "product_type_text": (hints or {}).get("product_type") or False,
            "color": (analysis["colors"] or [False])[0],
            "material": analysis["material"] or False,
            "category_id": category,
            "result_count": len(candidates),
            "exact_count": sum(c["exact"] for c in candidates),
            "no_match": not candidates,
            "unrelated": analysis["unrelated"] or (hints or {}).get("is_product") is False,
            "top_score": max((c["score"] for c in candidates), default=0),
            "duration_ms": int((time.monotonic() - start) * 1000),
            "quality": ",".join(quality),
            "vector": clip.to_text(analysis["vector"]),
            "analysis": stored,
            "candidates": candidates,
        })

    @api.model
    def _observations(self, search):
        """What was seen in the photo, in the customer's language. Visual only, never specifications."""
        _ = self.env._
        lang = self.env.lang
        analysis = search.analysis or {}
        hints = analysis.get("hints") or {}
        rows = []
        comma = "، " if (lang or "").startswith("ar") else ", "
        kind = vocabulary.label("type", analysis.get("type"), lang) or hints.get("product_type")
        if kind:
            rows.append({"key": "type", "label": _("Looks like"), "value": kind})
        if search.category_id:
            rows.append({"key": "category", "label": _("Closest category"),
                         "value": search.category_id.with_context(lang=lang).name})
        colors = [vocabulary.label("color", key, lang) for key in analysis.get("colors") or []]
        if colors:
            rows.append({"key": "color", "label": _("Main colour"), "value": comma.join(filter(None, colors))})
        if material := vocabulary.label("material", analysis.get("material"), lang):
            rows.append({"key": "material", "label": _("Material"), "value": material})
        styles = [vocabulary.label("style", key, lang) for key in analysis.get("styles") or []]
        if styles:
            rows.append({"key": "style", "label": _("Shape and design"), "value": comma.join(filter(None, styles))})
        if hints.get("brand"):
            rows.append({"key": "brand", "label": _("Brand or logo"), "value": hints["brand"]})
        return rows

    @api.model
    def _keyword(self, search):
        """Words for a normal search when no product matched the photo."""
        analysis = search.analysis or {}
        key = analysis.get("type")
        if key and key not in vocabulary.NEGATIVE_TYPES:
            return vocabulary.label("type", key, self.env.lang)
        return (analysis.get("hints") or {}).get("product_type") or ""
