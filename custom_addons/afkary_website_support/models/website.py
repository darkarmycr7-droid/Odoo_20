import datetime
import re
from urllib.parse import quote

from babel.dates import format_time, get_day_names
from babel.lists import format_list

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.misc import babel_locale_parse

from odoo.addons.base.models.res_partner import _tz_get

# Same order as datetime.weekday() and babel: Monday is 0.
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _digits(number):
    """Keep only the digits, converting Arabic-Indic ones (٠-٩) to 0-9."""
    return "".join(str(int(char)) for char in number or "" if char.isdecimal())


def _to_time(hour):
    minutes = round(hour * 60) % (24 * 60)
    return datetime.time(minutes // 60, minutes % 60)


class Website(models.Model):
    _inherit = "website"

    afk_support_whatsapp = fields.Boolean("WhatsApp Support", default=True)
    afk_support_whatsapp_number = fields.Char("WhatsApp Business Number")
    afk_support_call = fields.Boolean("Call Support", default=True)
    afk_support_phone = fields.Char("Customer Support Phone")
    # Left empty, the popup uses its own text, already translated to Arabic.
    afk_support_heading = fields.Char("Support Popup Heading", translate=True)
    afk_support_description = fields.Text("Support Popup Description", translate=True)
    afk_support_message = fields.Text("WhatsApp Welcome Message", translate=True)
    afk_support_position = fields.Selection(
        [("right", "Bottom right"), ("left", "Bottom left")],
        string="Support Button Position", default="right", required=True)
    afk_support_visibility = fields.Selection(
        [
            ("all", "All devices"),
            ("desktop", "Computers only"),
            ("mobile", "Phones and tablets only"),
            ("hidden", "Hidden"),
        ],
        string="Support Button Visibility", default="all", required=True)
    afk_support_hours = fields.Boolean("Support Working Hours")
    afk_support_hour_from = fields.Float("Support Opens At", default=9.0)
    afk_support_hour_to = fields.Float("Support Closes At", default=21.0)
    afk_support_tz = fields.Selection(
        _tz_get, string="Support Timezone", default="Asia/Kuwait", required=True)
    afk_support_mon = fields.Boolean("Support on Monday", default=True)
    afk_support_tue = fields.Boolean("Support on Tuesday", default=True)
    afk_support_wed = fields.Boolean("Support on Wednesday", default=True)
    afk_support_thu = fields.Boolean("Support on Thursday", default=True)
    afk_support_fri = fields.Boolean("Support on Friday", default=True)
    afk_support_sat = fields.Boolean("Support on Saturday", default=True)
    afk_support_sun = fields.Boolean("Support on Sunday", default=True)

    @api.constrains("afk_support_whatsapp_number")
    def _check_afk_support_whatsapp_number(self):
        for website in self.filtered("afk_support_whatsapp_number"):
            # International numbers: country code included, 15 digits at most.
            if not 8 <= len(website._get_afk_support_whatsapp_digits()) <= 15:
                raise ValidationError(_(
                    "The WhatsApp number must be a full international number with its"
                    " country code, for example +965 1234 5678."))

    @api.constrains("afk_support_phone")
    def _check_afk_support_phone(self):
        for website in self.filtered("afk_support_phone"):
            if (
                not re.fullmatch(r"\+?[\d\s().\-/]+", website.afk_support_phone.strip())
                or not 3 <= len(_digits(website.afk_support_phone)) <= 15
            ):
                raise ValidationError(_(
                    "The support phone number can only contain digits, spaces and"
                    " a leading +, for example +965 1234 5678."))

    @api.constrains(
        "afk_support_hours", "afk_support_hour_from", "afk_support_hour_to",
        *(f"afk_support_{day}" for day in WEEKDAYS))
    def _check_afk_support_hours(self):
        for website in self.filtered("afk_support_hours"):
            start, end = website.afk_support_hour_from, website.afk_support_hour_to
            if not (0 <= start < 24 and 0 <= end <= 24) or start == end:
                raise ValidationError(_(
                    "Support hours must be between 00:00 and 24:00, with different"
                    " opening and closing times."))
            if not website._get_afk_support_days():
                raise ValidationError(_("Select at least one support working day."))

    def _get_afk_support_whatsapp_digits(self):
        # wa.me wants the country code without + or 00
        return _digits(self.afk_support_whatsapp_number).removeprefix("00")

    def _get_afk_support_days(self):
        return [index for index, day in enumerate(WEEKDAYS) if self[f"afk_support_{day}"]]

    def _get_afk_support_hours_label(self):
        """Readable working hours in the visitor's language,
        e.g. "Saturday – Thursday, 9:00 AM – 9:00 PM"."""
        locale = babel_locale_parse(self.env.lang)
        names = get_day_names("wide", locale=locale)
        days = self._get_afk_support_days()
        # Days opening a run: the day before is off (the week is a circle).
        starts = [day for day in days if (day - 1) % 7 not in days]
        if not starts:
            label = _("Every day")
        elif len(starts) == 1 and len(days) > 2:
            label = f"{names[starts[0]]} – {names[(starts[0] + len(days) - 1) % 7]}"
        else:
            label = format_list([names[day] for day in days], locale=locale)
        start, end = (
            format_time(_to_time(hour), "short", locale=locale)
            for hour in (self.afk_support_hour_from, self.afk_support_hour_to)
        )
        return _("%(days)s, %(start)s – %(end)s", days=label, start=start, end=end)

    def _get_afk_support_data(self):
        """Values for the support popup template, or False when there is nothing to show."""
        self.ensure_one()
        whatsapp = self.afk_support_whatsapp and self._get_afk_support_whatsapp_digits()
        phone = self.afk_support_phone if self.afk_support_call else False
        if self.afk_support_visibility == "hidden" or not (whatsapp or phone):
            return False
        message = self.afk_support_message or _(
            "Hello Afkary Expo Support Team, I need assistance. Can you please help me?")
        return {
            "whatsapp_url": whatsapp and f"https://wa.me/{whatsapp}?text={quote(message)}",
            "phone": phone,
            "phone_url": phone and "tel:{}{}".format(
                "+" if phone.strip().startswith("+") else "", _digits(phone)),
            "heading": self.afk_support_heading or _("How Can We Help You?"),
            "description": self.afk_support_description or _(
                "Our support team is here to assist you."
                " Choose your preferred way to contact us."),
            "position": self.afk_support_position,
            "visibility": self.afk_support_visibility,
            # Open or closed is worked out in the browser: pages can be cached.
            "hours": self.afk_support_hours and {
                "label": self._get_afk_support_hours_label(),
                "from": self.afk_support_hour_from,
                "to": self.afk_support_hour_to,
                "days": ",".join(str(day) for day in self._get_afk_support_days()),
                "tz": self.afk_support_tz,
            },
        }
