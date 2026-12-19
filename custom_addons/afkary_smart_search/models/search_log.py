from datetime import timedelta

from odoo import api, fields, models

from ..tools import normalize_text

MAX_TERM_LENGTH = 80
RETENTION_DAYS = 365
TRENDING_DAYS = 30


class AfkarySearchLog(models.Model):
    """One row per search submitted on the shop page.

    Only the words, language, website and number of results are stored: no
    customer, session or IP address.
    """

    _name = "afkary.search.log"
    _description = "Website search"
    _order = "create_date desc, id desc"
    _rec_name = "term"

    term = fields.Char(required=True, readonly=True)
    normalized_term = fields.Char(string="Normalized", required=True, readonly=True, index=True)
    lang = fields.Char(string="Language", readonly=True)
    website_id = fields.Many2one("website", readonly=True, index=True, ondelete="cascade")
    result_count = fields.Integer(string="Results", readonly=True, aggregator="avg")
    zero_result = fields.Boolean(string="No Results", readonly=True, index=True)

    @api.model
    def _log_search(self, term, result_count, website, lang):
        term = " ".join((term or "").split())[:MAX_TERM_LENGTH]
        normalized = normalize_text(term)
        if not normalized:
            return False
        return self.sudo().create({
            "term": term,
            "normalized_term": normalized,
            "lang": lang,
            "website_id": website.id,
            "result_count": result_count or 0,
            "zero_result": not result_count,
        })

    @api.model
    def _get_trending(self, website, lang, limit=5):
        """Most searched terms (with results) of the last days, in ``lang``.

        A term must have been searched at least ``afkary_smart_search.trending_min_count``
        times (system parameter, default 3; 0 turns trending off).
        """
        min_count = self.env["ir.config_parameter"].sudo().get_int(
            "afkary_smart_search.trending_min_count", 3
        )
        if min_count <= 0:
            return []
        since = fields.Datetime.now() - timedelta(days=TRENDING_DAYS)
        Log = self.sudo()
        domain = [
            ("website_id", "=", website.id),
            ("lang", "=", lang),
            ("create_date", ">=", since),
            ("zero_result", "=", False),
        ]
        groups = Log._read_group(
            domain,
            ["normalized_term"],
            ["__count"],
            having=[("__count", ">=", min_count)],
            order="__count desc",
            limit=limit,
        )
        trending = []
        for normalized, _count in groups:
            latest = Log.search(domain + [("normalized_term", "=", normalized)], limit=1)
            trending.append(latest.term)
        return trending

    @api.autovacuum
    def _gc_old_searches(self):
        limit_date = fields.Datetime.now() - timedelta(days=RETENTION_DAYS)
        self.sudo().search([("create_date", "<", limit_date)]).unlink()
