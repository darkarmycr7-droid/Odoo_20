"""The conversation: from a customer's message to a reply made of real products.

``state`` is the memory of one visit, kept in the visitor's session. It only
holds ids and the last request; every price shown is read again from Odoo.
"""

import json
import logging
import time

from odoo import api, models
from odoo.tools import format_amount

from odoo.addons.afkary_smart_search.tools import normalize_text

from ..tools import rules
from ..tools.intent import clean_intent, new_intent, new_item
from ..tools.text import phrase_matches, stem, tokenize
from .afkary_ai_provider import ProviderError

_logger = logging.getLogger(__name__)

PAGE = 4  # products shown at first, and by each "Load more"
MAX_TURNS = 2  # exchanges shown again when the visitor moves to another page


def new_state(token):
    return {"token": token, "wish": None, "shown": [], "rest": [], "focus": None, "turns": [], "added": []}


class AfkaryAiAssistant(models.AbstractModel):
    _name = "afkary.ai.assistant"
    _description = "AI product finder: conversation"

    # ------------------------------------------------------------------
    # Understanding
    # ------------------------------------------------------------------

    @api.model
    def _understand(self, message, state):
        """(request, who understood it): the AI provider, or the built-in rules."""
        website = self.env.website
        vocabulary = self.env["afkary.ai.finder"]._vocabulary()
        memory = website.afk_ai_memory
        wish = state["wish"] if memory else None
        shown = state["shown"] if memory else []
        known = {rules.known_phrase(name) for c in vocabulary["categories"] for name in c["names"].values()}
        brands = {
            stem(token) for value in vocabulary["values"].values() if value["role"] == "brand" for token in value["tokens"]
        }
        prices = [entry["price"] for entry in state["shown"] + state["rest"] if entry["price"]]
        simple = rules.parse(
            message, previous=wish, has_results=bool(shown), brands=brands, known_phrases=known - {""},
            focus_price=min(prices) if prices else None,
        )
        if self._needs_no_ai(message, simple, known) or not self._may_call_ai(website):
            return simple, "rules"
        context = {}
        if memory and (wish or shown):
            context = {
                "previous_request": self._compact(wish) if wish else None,
                "products_shown": [
                    {"position": position, "name": self.env["product.template"].browse(entry["template_id"]).exists().name}
                    for position, entry in enumerate(shown, 1)
                ][:12],
                "in_focus": state["focus"] + 1 if state["focus"] is not None else None,
            }
        called = []
        try:
            if context:
                raw = self.env["afkary.ai.provider"]._interpret(website, message, context, vocabulary)
                called.append(True)
            else:
                raw = json.loads(self._interpret_once(
                    website.id, website.sudo().afk_ai_provider, website.sudo().afk_ai_model,
                    int(time.time() / 3600), normalize_text(message), message, called))
        except ProviderError as error:
            _logger.warning("AI product finder: %s. Using the keyword search.", error)
            self.env["afkary.ai.provider"]._pause(website, error.pause)
            return simple, "rules"
        category_ids = {category["id"] for category in vocabulary["categories"]}
        return clean_intent(raw, category_ids), "ai" if called else "ai_cached"

    @api.model
    @api.ormcache("website_id", "provider", "model", "hour", "key")
    def _interpret_once(self, website_id, provider, model, hour, key, message, called):
        """The same first question is only paid once an hour."""
        called.append(True)
        raw = self.env["afkary.ai.provider"]._interpret(
            self.env.website, message, {}, self.env["afkary.ai.finder"]._vocabulary())
        return json.dumps(raw)

    @api.model
    def _needs_no_ai(self, message, simple, known):
        return (
            simple["intent"] == "more"
            or (simple["intent"] == "chat" and rules.is_small_talk(message))
            or rules.known_phrase(message) in known - {""}
            or message in self.env.website._get_afk_ai_suggestions()
        )

    @api.model
    def _may_call_ai(self, website):
        if not self.env["afkary.ai.provider"]._is_available(website):
            return False
        limit = website.sudo().afk_ai_daily_limit
        return not limit or self.env["afkary.ai.search"]._ai_calls_today(website) < limit

    @api.model
    def _compact(self, wish):
        def filled(values):
            return {key: value for key, value in values.items() if value not in (None, False, [], "")}

        return {**filled({**wish, "items": None}), "items": [filled(item) for item in wish["items"]]}

    # ------------------------------------------------------------------
    # Replies
    # ------------------------------------------------------------------

    @api.model
    def _ask(self, message, state, page_template=None):
        """Answer a message: ``{"text", "groups", "table", "cart", "remaining"}``."""
        wish, source = self._understand(message, state)
        if wish["intent"] == "more":
            return self._more(state)
        results = []
        reply = getattr(self, f"_reply_{wish['intent']}")(message, wish, state, page_template, results)
        self.env["afkary.ai.search"]._log(
            self.env.website, state["token"], message, wish["intent"], source, results)
        return self._finish(reply, message, state)

    @api.model
    def _finish(self, reply, message, state):
        state["turns"] = [*state["turns"], {
            "message": message, "text": reply["text"], "table": bool(reply.get("table")),
            "groups": [{"title": group["title"], "entries": group["entries"]} for group in reply.get("groups", ())],
        }][-MAX_TURNS:]
        return self._render(reply, state)

    @api.model
    def _render(self, reply, state):
        """Turn entries into cards, with today's data, numbered as the customer sees them."""
        finder = self.env["afkary.ai.finder"]
        numbers = {}
        for number, entry in enumerate(state["shown"], 1):
            numbers.setdefault(entry["template_id"], number)
        groups = []
        for group in reply.get("groups", ()):
            cards = []
            for entry in group["entries"]:
                if card := finder._card(entry):
                    cards.append({**card, "number": numbers.get(entry["template_id"])})
            if cards:
                groups.append({"title": group["title"], "cards": cards})
        table = []
        if reply.get("table") and groups:
            table = finder._comparison(groups[0]["cards"])
        return {
            "text": reply["text"], "groups": groups, "table": table, "cart": reply.get("cart", []),
            "remaining": len(state["rest"]) if reply.get("is_list") else 0, "is_list": bool(reply.get("is_list")),
        }

    @api.model
    def _show(self, state, text, groups, wish=None):
        """Reply with a new list: it becomes the one that "the first one" refers to."""
        shown, rest, visible = [], [], []
        for title, entries in groups:
            if not entries:
                continue
            room = PAGE if len(groups) == 1 or not shown else min(PAGE, max(2, PAGE - len(groups) + 1))
            visible.append({"title": title, "entries": entries[:room]})
            shown += entries[:room]
            rest += entries[room:]
        state.update(
            shown=shown, rest=rest, focus=0 if len(shown) == 1 and not rest else None, wish=wish or state["wish"])
        return {"text": text, "groups": visible, "is_list": True}

    @api.model
    def _more(self, state):
        entries, state["rest"] = state["rest"][:PAGE], state["rest"][PAGE:]
        state["shown"] = state["shown"] + entries
        if not entries:
            return self._render({"text": self.env._("That's everything I found for this request.")}, state)
        if state["turns"]:
            groups = state["turns"][-1]["groups"]
            if groups:
                groups[-1]["entries"] = groups[-1]["entries"] + entries
        reply = self._render({"text": "", "groups": [{"title": "", "entries": entries}], "is_list": True}, state)
        return {**reply, "is_more": True}

    # -------------------------------------------------------------- search

    @api.model
    def _label(self, item, message):
        return item["phrases"][0] if item["phrases"] else message

    @api.model
    def _reply_search(self, message, wish, state, page_template, results):
        _ = self.env._
        finder, website = self.env["afkary.ai.finder"], self.env.website
        limit = max(website.afk_ai_max_results, 1)
        items = wish["items"] or [new_item()]
        found = []
        for item in items:
            result = finder._search_item(item, wish, threshold=website.afk_ai_threshold, limit=limit)
            found.append((item, result))
            top = (result["exact"] or result["alternatives"])[:1]
            category = self.env["product.public.category"].browse(item["category_ids"][:1])
            if not category and top and item["phrases"]:
                category = self.env["product.template"].browse(top[0]["template_id"]).public_categ_ids[:1]
            results.append((normalize_text(item["phrases"][0]) if item["phrases"] else "", category, len(result["exact"])))
        if len(found) > 1:
            return self._reply_several(found, wish, state)

        item, result = found[0]
        exact, alternatives = result["exact"], result["alternatives"]
        label = self._label(item, message)
        if wish.get("cheaper") and not exact:
            return {"text": _("What I showed you is already the cheapest for this request.")}
        if exact:
            text = _("Here is what I found.") if len(exact) > 1 else _("I found one product that matches.")
            if wish["sort"] == "best_selling":
                templates = self.env["product.template"].browse([entry["template_id"] for entry in exact])
                sold = templates._afk_popularity()
                if best := [entry for entry in exact if sold.get(entry["template_id"])]:
                    exact, alternatives = best, []
                    text = _("These are our best sellers of the last 90 days.")
                else:
                    text = _("There are too few recent sales to rank these products, so here is the selection.")
            if result["corrected"]:
                text = _("I searched for “%s”.", result["corrected"]) + " " + text
            if item["people"]:
                text += " " + _(
                    "Quantities are set to one each for %s people, counting the pieces of each set. Change them as you like.",
                    item["people"])
            groups = [("", exact)]
            if len(exact) < PAGE and alternatives:
                groups.append((_("Close, but not an exact match"), alternatives[:PAGE]))
            return self._show(state, text, groups, wish)
        if alternatives:
            text = _("I couldn't find an exact match for “%s”. These are the closest products; each one says what differs.", message)
            return self._show(state, text, [("", alternatives)], wish)
        text = _("We don't have “%s” in the shop at the moment.", label)
        if website.afk_ai_recommend:
            best = [finder._entry(t) for t in finder._keep_visible(finder._best_sellers(), wish)]
            if best:
                return self._show(state, text + " " + _("Here are some popular products instead."),
                                  [(_("Popular products"), best)], wish)
        state.update(shown=[], rest=[], focus=None, wish=wish)
        return {"text": text + " " + _("Try describing it another way.")}

    @api.model
    def _reply_several(self, found, wish, state):
        _ = self.env._
        groups, missing = [], []
        for item, result in found:
            label = self._label(item, "")
            title = f"{item['quantity']} × {label}" if item["quantity"] else label
            if result["exact"]:
                groups.append((title, result["exact"]))
            elif result["alternatives"]:
                groups.append((_("%s: no exact match, closest products", title), result["alternatives"]))
            else:
                missing.append(label)
        text = _("Here is what I found for each product on your list.") if groups else ""
        if missing:
            text = f"{text} {_('We don’t have these in the shop: %s.', ', '.join(missing))}".strip()
        reply = self._show(state, text, groups, wish)
        # Lists of several products stay short: "Load more" would mix them.
        state["rest"] = []
        return reply

    # --------------------------------------------------- products shown

    @api.model
    def _designated(self, wish, state, page_template=None, count=1):
        """Entries the customer is talking about, or an empty list."""
        shown = state["shown"]
        if wish["references"]:
            return [shown[position - 1] for position in wish["references"] if position <= len(shown)]
        named = []
        for item in wish["items"]:
            entry = self._named(item, state)
            if entry:
                named.append(entry)
        if wish["items"]:
            return named
        if count > 1:
            return shown[:count] if len(shown) >= count else []
        if state["focus"] is not None and state["focus"] < len(shown):
            return [shown[state["focus"]]]
        if page_template:
            return [self.env["afkary.ai.finder"]._entry(page_template)]
        return shown if len(shown) == 1 else []

    @api.model
    def _named(self, item, state):
        """The one product meant by a name, among those shown first. None if unclear."""
        words = [tokenize(phrase) for phrase in item["phrases"]]
        candidates = [
            (entry, self.env["product.template"].browse(entry["template_id"]).exists()) for entry in state["shown"]
        ]
        candidates = [
            (entry, template) for entry, template in candidates
            if template and any(phrase_matches(phrase, tokenize(template.afk_name_key)) for phrase in words)
        ]
        if not candidates:
            result = self.env["afkary.ai.finder"]._search_item(item, new_intent(), limit=5)
            return result["exact"][0] if len(result["exact"]) == 1 else self._exactly_named(
                [(e, self.env["product.template"].browse(e["template_id"])) for e in result["exact"]], words)
        return candidates[0][0] if len(candidates) == 1 else self._exactly_named(candidates, words)

    @api.model
    def _exactly_named(self, candidates, words):
        wanted = [{stem(word) for word in phrase} for phrase in words]
        langs = [code for code, _name in self.env["res.lang"].get_installed()]
        for entry, template in candidates:
            names = [{stem(t) for t in tokenize(template.with_context(lang=lang).name)} for lang in langs]
            if any(phrase == name for phrase in wanted for name in names):
                return entry
        return None

    @api.model
    def _product_label(self, entry):
        template = self.env["product.template"].browse(entry["template_id"])
        values = self.env["product.template.attribute.value"].browse(entry["ptav_ids"]).exists()
        values = values.filtered(lambda ptav: len(ptav.attribute_line_id.value_ids) > 1)
        return f"{template.name} ({', '.join(values.mapped('name'))})" if values else template.name

    @api.model
    def _reply_pick(self, message, wish, state, page_template, results):
        _ = self.env._
        entries, pick = state["shown"] + state["rest"], wish["pick"] or "cheapest"
        if not entries:
            return {"text": _("Tell me what you are looking for first, then I can compare the results for you.")}
        # "The cheapest" of the vases is a vase, not a product listed next to them.
        candidates = [entry for entry in entries if not entry["issues"]] or entries
        finder = self.env["afkary.ai.finder"]
        cards = {i: card for i, entry in enumerate(entries) if entry in candidates and (card := finder._card(entry))}
        templates = {i: self.env["product.template"].browse(entries[i]["template_id"]) for i in cards}
        if not cards:
            return {"text": _("These products are no longer available.")}
        if pick in ("cheapest", "most_expensive"):
            prices = {i: finder._live_price(entries[i]) for i in cards}
            index = (min if pick == "cheapest" else max)(prices, key=prices.get)
            sentence = _("The cheapest is %(name)s at %(price)s.") if pick == "cheapest" else _(
                "The most expensive is %(name)s at %(price)s.")
        elif pick == "best_rated":
            ratings = {i: (cards[i]["rating"], cards[i]["rating_count"]) for i in cards}
            index = max(ratings, key=ratings.get)
            if not ratings[index][1]:
                return {"text": _("None of these products has customer reviews yet.")}
            sentence = _("The best rated is %(name)s at %(price)s.")
        else:
            sold = self.env["product.template"].browse([t.id for t in templates.values()])._afk_popularity()
            index = max(templates, key=lambda i: sold.get(templates[i].id, 0))
            if not sold.get(templates[index].id):
                return {"text": _("None of these products has enough recent sales to say.")}
            sentence = _("The best seller is %(name)s at %(price)s.")
        entry = entries[index]
        if index >= len(state["shown"]):
            state["rest"] = [e for e in state["rest"] if e is not entry]
            state["shown"] = [*state["shown"], entry]
            index = len(state["shown"]) - 1
        state["focus"] = index
        price = format_amount(self.env, finder._live_price(entry), self.env.website.currency_id)
        return {
            "text": sentence % {"name": self._product_label(entry), "price": price},
            "groups": [{"title": "", "entries": [entry]}],
        }

    @api.model
    def _reply_compare(self, message, wish, state, page_template, results):
        _ = self.env._
        entries = self._designated(wish, state, count=2)[:4]
        unique = list({(entry["template_id"], entry["product_id"]): entry for entry in entries}.values())
        if len(unique) < 2:
            return {"text": _("Which products should I compare? Give me their numbers or names, for example “compare 1 and 2”.")}
        if wish["items"] and not wish["references"]:
            state.update(shown=unique, rest=[], focus=None)
        return {"text": _("Here they are side by side."), "groups": [{"title": "", "entries": unique}], "table": True}

    @api.model
    def _reply_similar(self, message, wish, state, page_template, results):
        _ = self.env._
        entries = self._designated(wish, state, page_template)
        if not entries:
            return {"text": _("Which product do you mean? Give me its number or name, for example “similar to number 1”.")}
        return self._similar_reply(self.env["product.template"].browse(entries[0]["template_id"]), wish, state)

    @api.model
    def _similar_to(self, template, state):
        """The "Similar" button of a card."""
        message = self.env._("Similar to %s", template.name)
        self.env["afkary.ai.search"]._log(self.env.website, state["token"], message, "similar", "rules", [])
        return self._finish(self._similar_reply(template, new_intent(), state), message, state)

    @api.model
    def _similar_reply(self, template, wish, state):
        _ = self.env._
        finder = self.env["afkary.ai.finder"]
        similar = finder._keep_visible(finder._similar(template), wish, limit=self.env.website.afk_ai_max_results)
        if not similar:
            return {"text": _("I couldn't find a product similar to %s.", template.name)}
        return self._show(state, _("These are similar to %s.", template.name), [("", [finder._entry(t) for t in similar])])

    @api.model
    def _reply_related(self, message, wish, state, page_template, results):
        _ = self.env._
        entries = self._designated(wish, state, page_template)
        if not entries:
            return {"text": _("Which product do you mean? Give me its number or name.")}
        template = self.env["product.template"].browse(entries[0]["template_id"])
        groups = self._related_groups(template, wish)
        if groups:
            return self._show(state, _("This goes with %s.", template.name), groups)
        return {"text": _("No accessories are listed for %s, and it has too few orders to see what customers buy with it.", template.name)}

    @api.model
    def _related_groups(self, template, wish=None):
        finder = self.env["afkary.ai.finder"]
        accessories = finder._keep_visible(finder._accessories(template), wish, exclude=template.ids)
        together = finder._keep_visible(
            finder._bought_together(template), wish, exclude=(template | accessories).ids)
        return [(title, [finder._entry(t) for t in templates]) for title, templates in (
            (self.env._("Accessories"), accessories), (self.env._("Frequently bought together"), together),
        ) if templates]

    # ---------------------------------------------------------------- cart

    @api.model
    def _reply_add_to_cart(self, message, wish, state, page_template, results):
        _ = self.env._
        finder = self.env["afkary.ai.finder"]
        details = wish["items"][0] if len(wish["items"]) == 1 else None
        if details and not details["phrases"]:
            wish = {**wish, "items": []}  # "add the first one in olive"
        entries = self._designated(wish, state, page_template)
        if not entries or (wish["items"] and not wish["references"] and len(entries) < len(wish["items"])):
            if details and details["phrases"]:
                found = finder._search_item(details, new_intent(), limit=self.env.website.afk_ai_max_results)
                if options := found["exact"] or found["alternatives"]:
                    return self._show(state, _("Which one should I add? Tell me its number, or use its button."),
                                      [("", options)], new_intent(items=[details]))
                return {"text": _("We don't have “%s” in the shop at the moment.", details["phrases"][0])}
            return {"text": _("Which product should I add? Tell me its number, for example “add 2 of number 1”.")}
        cart, problems, shown = [], [], []
        for position, entry in enumerate(entries):
            if details and any(details[key] for key in ("colors", "sizes", "materials")):
                entry, missing = finder._with_values(entry, details)
                if missing:
                    problems.append(_("%(name)s doesn't come in %(value)s.", name=self._product_label(entry), value=", ".join(missing)))
                    shown.append(entry)
                    continue
            quantity = wish["quantity"] or 1
            if not wish["quantity"] and wish["items"] and position < len(wish["items"]):
                quantity = wish["items"][position]["quantity"] or 1
            entry = {**entry, "quantity": quantity}
            card = finder._card(entry)
            if not card:
                problems.append(_("This product is no longer available."))
            elif not card["can_add"]:
                shown.append(entry)
                problems.append(
                    _("%s is out of stock.", card["name"]) if card["stock"]["state"] == "out"
                    else _("%s has options to choose on its page.", card["name"]))
            else:
                cart.append({key: card[key] for key in ("template_id", "product_id", "ptav_ids", "no_variant_ids", "quantity")})
        return {
            "text": " ".join(problems), "cart": cart,
            "groups": [{"title": "", "entries": shown}] if shown else [],
        }

    @api.model
    def _position(self, state, entry):
        """Index of a product among those shown, adding it at the end if needed."""
        for index, shown in enumerate(state["shown"]):
            if shown["template_id"] == entry["template_id"]:
                return index
        state["shown"] = [*state["shown"], entry]
        return len(state["shown"]) - 1

    @api.model
    def _confirm_added(self, state):
        """What really went into the cart, as recorded by the cart itself."""
        _ = self.env._
        added, state["added"] = state["added"], []
        if not added:
            return None
        lines = [f"{line['quantity']} × {line['name']}" for line in added]
        reply = {"text": _("Added to your cart: %s.", ", ".join(lines))}
        if len(added) == 1:
            template = self.env["product.template"].browse(added[0]["template_id"])
            # "What goes with it?" is about this product from now on.
            state["focus"] = self._position(state, self.env["afkary.ai.finder"]._entry(template))
            if self.env.website.afk_ai_recommend and (groups := self._related_groups(template)):
                title, entries = groups[0]
                for entry in entries:
                    self._position(state, entry)
                reply["groups"] = [{"title": title, "entries": entries}]
        return self._finish(reply, "", state)

    # ---------------------------------------------------------------- other

    @api.model
    def _reply_chat(self, message, wish, state, page_template, results):
        return {"text": self.env._(
            "I can help you find products in this shop. Describe what you need: the product, its colour, its size, "
            "your budget, or who it is for.")}
