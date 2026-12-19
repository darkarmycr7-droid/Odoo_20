import re
import secrets
import time

from odoo.fields import Domain
from odoo.http import request, route

from odoo.addons.afkary_smart_search.tools import normalize_text
from odoo.addons.website_sale.controllers.cart import Cart

from ..models.assistant import new_state

SESSION_KEY = "afk_ai_finder"
MAX_LENGTH = 300
MESSAGES_PER_MINUTE = 20
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f‎‏‪-‮]")


def clean_message(message):
    if not isinstance(message, str):
        return ""
    return " ".join(_CONTROL_CHARS.sub(" ", message).split())[:MAX_LENGTH]


class AfkaryAiFinderController(Cart):

    def _finder_state(self, create=True):
        state = request.session.get(SESSION_KEY)
        if not state and create:
            state = new_state(secrets.token_hex(8))
        return state and {**new_state(None), **state}

    def _finder_save(self, state):
        request.session[SESSION_KEY] = state

    def _finder_enabled(self):
        return request.env.website._is_afk_ai_enabled()

    def _finder_template(self, template_id):
        """A published product of this website, or an empty record."""
        Template = request.env["product.template"]
        if not isinstance(template_id, int):
            return Template
        domain = request.env["afkary.ai.finder"]._visible_products_domain()
        return Template.search(domain & Domain("id", "=", template_id), limit=1)

    @route("/afkary/finder/start", type="jsonrpc", auth="public", website=True)
    def afkary_finder_start(self):
        """Texts of the empty panel, and the conversation under way with today's prices."""
        if not self._finder_enabled():
            return {}
        website, assistant = request.env.website, request.env["afkary.ai.assistant"]
        state = self._finder_state(create=False)
        turns = []
        if state and website.afk_ai_memory:
            last = len(state["turns"]) - 1
            for index, turn in enumerate(state["turns"]):
                reply = assistant._render({**turn, "is_list": index == last}, state)
                turns.append({"message": turn["message"], "reply": reply})
        return {"suggestions": website._get_afk_ai_suggestions(), "turns": turns}

    @route("/afkary/finder/ask", type="jsonrpc", auth="public", website=True)
    def afkary_finder_ask(self, message="", page_template_id=None):
        message = clean_message(message)
        if not self._finder_enabled() or not normalize_text(message):
            return {}
        state = self._finder_state()
        now = time.time()
        recent = [moment for moment in state.get("times", []) if now - moment < 60]
        if len(recent) >= MESSAGES_PER_MINUTE:
            return {"text": request.env._("That's a lot of messages at once. Please wait a minute and try again.")}
        state["times"] = [*recent, now]
        reply = request.env["afkary.ai.assistant"]._ask(message, state, self._finder_template(page_template_id))
        self._finder_save(state)
        return reply

    @route("/afkary/finder/more", type="jsonrpc", auth="public", website=True)
    def afkary_finder_more(self):
        state = self._finder_state(create=False)
        if not state or not self._finder_enabled():
            return {}
        reply = request.env["afkary.ai.assistant"]._more(state)
        self._finder_save(state)
        return reply

    @route("/afkary/finder/similar", type="jsonrpc", auth="public", website=True)
    def afkary_finder_similar(self, template_id=None):
        template = self._finder_template(template_id)
        if not template or not self._finder_enabled():
            return {}
        state = self._finder_state()
        reply = request.env["afkary.ai.assistant"]._similar_to(template, state)
        self._finder_save(state)
        return reply

    @route("/afkary/finder/viewed", type="jsonrpc", auth="public", website=True)
    def afkary_finder_viewed(self, template_id=None):
        state = self._finder_state(create=False)
        if not state or not self._finder_enabled():
            return False
        # Only products the assistant did show, each once per conversation.
        shown = {entry["template_id"] for turn in state["turns"] for group in turn["groups"] for entry in group["entries"]}
        viewed = state.get("viewed", [])
        if template_id in shown and template_id not in viewed and (template := self._finder_template(template_id)):
            request.env["afkary.ai.event"]._log(request.env.website, state["token"], "view", template)
            state["viewed"] = [*viewed, template_id]
        # From now on "it" is the product of the page being opened.
        self._finder_save({**state, "focus": None})
        return True

    @route("/afkary/finder/added", type="jsonrpc", auth="public", website=True)
    def afkary_finder_added(self):
        """Confirmation of what the cart accepted since the last call."""
        state = self._finder_state(create=False)
        if not state or not self._finder_enabled():
            return {}
        reply = request.env["afkary.ai.assistant"]._confirm_added(state)
        self._finder_save(state)
        return reply or {}

    @route("/afkary/finder/clear", type="jsonrpc", auth="public", website=True)
    def afkary_finder_clear(self):
        state = self._finder_state(create=False)
        if state:
            # Same visit for the statistics, nothing else is remembered.
            self._finder_save({**new_state(state["token"]), "times": state.get("times", [])})
        return True

    @route()
    def add_to_cart(self, product_template_id, product_id, quantity, *args, afk_finder=False, **kwargs):
        """Record the products added from the assistant; the cart itself is unchanged."""
        if not afk_finder:
            return super().add_to_cart(product_template_id, product_id, quantity, *args, **kwargs)
        before = request.cart.cart_quantity if request.cart else 0
        result = super().add_to_cart(product_template_id, product_id, quantity, *args, **kwargs)
        added = int(result.get("cart_quantity", 0) - before)
        state = self._finder_state(create=False)
        template = self._finder_template(product_template_id)
        if added > 0 and state and template and self._finder_enabled():
            request.env["afkary.ai.event"]._log(
                request.env.website, state["token"], "cart", template, added, request.cart)
            product = request.env["product.product"].browse(product_id)
            values = product.product_template_attribute_value_ids.filtered(
                lambda ptav: len(ptav.attribute_line_id.value_ids) > 1)
            name = f"{template.name} ({', '.join(values.mapped('name'))})" if values else template.name
            state["added"] = [*state["added"], {"template_id": template.id, "name": name, "quantity": added}][-10:]
            self._finder_save(state)
        return result
