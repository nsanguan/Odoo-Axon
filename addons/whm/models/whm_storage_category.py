# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Extend stock.storage.category with CBM volume and LPN count capacity limits."""
from odoo import fields, models


class WhmStorageCategory(models.Model):
    _inherit = 'stock.storage.category'

    max_volume = fields.Float(
        'Max Volume (m³)',
        digits=(10, 4),
        help='Maximum total CBM volume this location category can hold. 0 = unlimited.',
    )
    max_lpn_count = fields.Integer(
        'Max LPN Count',
        help='Maximum number of LPN packages allowed simultaneously in locations '
             'using this category. 0 = unlimited.',
    )
