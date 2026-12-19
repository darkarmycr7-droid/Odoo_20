"""Product changes that affect the image index start the indexing job.

The job compares the index with the catalogue, so these hooks only need to say
"something may have changed"; they never compute anything themselves.
"""

from odoo import api, models

TEMPLATE_FIELDS = {
    "is_published", "website_published", "active", "sale_ok", "image_1920", "name", "public_categ_ids",
    "website_id", "company_id", "product_template_image_ids",
}
VARIANT_FIELDS = {"image_variant_1920", "active", "product_template_attribute_value_ids"}
IMAGE_FIELDS = {"image_1920", "attribute_value_ids", "product_tmpl_id", "sequence"}


class ProductTemplate(models.Model):
    _inherit = "product.template"

    @api.model_create_multi
    def create(self, vals_list):
        templates = super().create(vals_list)
        if templates.filtered("is_published"):
            self.env["afkary.visual.index"]._trigger()
        return templates

    def write(self, vals):
        result = super().write(vals)
        if TEMPLATE_FIELDS & vals.keys():
            self.env["afkary.visual.index"]._trigger()
        return result


class ProductProduct(models.Model):
    _inherit = "product.product"

    @api.model_create_multi
    def create(self, vals_list):
        products = super().create(vals_list)
        if any(vals.get("image_variant_1920") for vals in vals_list):
            self.env["afkary.visual.index"]._trigger()
        return products

    def write(self, vals):
        result = super().write(vals)
        if VARIANT_FIELDS & vals.keys():
            self.env["afkary.visual.index"]._trigger()
        return result


class ProductImage(models.Model):
    _inherit = "product.image"

    @api.model_create_multi
    def create(self, vals_list):
        images = super().create(vals_list)
        self.env["afkary.visual.index"]._trigger()
        return images

    def write(self, vals):
        result = super().write(vals)
        if IMAGE_FIELDS & vals.keys():
            self.env["afkary.visual.index"]._trigger()
        return result

    def unlink(self):
        result = super().unlink()
        self.env["afkary.visual.index"]._trigger()
        return result
