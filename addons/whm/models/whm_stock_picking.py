# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Extend stock.picking with WHM GRN (receiving) pack wizard opener."""
from odoo import models


class WhmStockPicking(models.Model):
    _inherit = 'stock.picking'

    def action_open_grn_pack_wizard(self):
        """Open the GRN Pack Wizard to assign incoming move lines to an LPN."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Pack into LPN — {self.name}',
            'res_model': 'whm.grn.pack.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_picking_id': self.id},
        }
