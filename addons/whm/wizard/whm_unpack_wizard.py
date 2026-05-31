# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Partial unpack wizard — select specific quants from an LPN to release."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class WhmUnpackWizardLine(models.TransientModel):
    _name = 'whm.unpack.wizard.line'
    _description = 'WHM Unpack Wizard Line'

    wizard_id = fields.Many2one('whm.unpack.wizard', ondelete='cascade')
    quant_id = fields.Many2one('stock.quant', string='Content', readonly=True)
    product_id = fields.Many2one(related='quant_id.product_id', readonly=True)
    lot_id = fields.Many2one(related='quant_id.lot_id', string='Lot/Serial', readonly=True)
    available_qty = fields.Float(related='quant_id.quantity', string='Available Qty', readonly=True)
    unpack_qty = fields.Float('Qty to Unpack', digits='Product Unit of Measure')
    uom_id = fields.Many2one(related='quant_id.product_uom_id', readonly=True)
    selected = fields.Boolean('Unpack', default=False)


class WhmUnpackWizard(models.TransientModel):
    _name = 'whm.unpack.wizard'
    _description = 'WHM Partial Unpack Wizard'

    lpn_id = fields.Many2one('stock.package', string='LPN', readonly=True)
    line_ids = fields.One2many('whm.unpack.wizard.line', 'wizard_id', string='Contents')
    destination_location_id = fields.Many2one(
        'stock.location',
        string='Destination Location',
        required=True,
        domain=[('usage', '=', 'internal')],
        help='Location where unpacked goods will be placed.',
    )

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        lpn_id = self.env.context.get('default_lpn_id')
        if lpn_id:
            lpn = self.env['stock.package'].browse(lpn_id)
            res['lpn_id'] = lpn.id
            res['line_ids'] = [
                (0, 0, {
                    'quant_id': quant.id,
                    'unpack_qty': quant.quantity,
                    'selected': False,
                })
                for quant in lpn.contained_quant_ids
            ]
            if lpn.location_id:
                res['destination_location_id'] = lpn.location_id.id
        return res

    def action_unpack(self):
        self.ensure_one()
        selected = self.line_ids.filtered(lambda l: l.selected and l.unpack_qty > 0)
        if not selected:
            raise UserError('Select at least one line with a quantity greater than 0.')
        for line in selected:
            if line.unpack_qty > line.quant_id.quantity:
                raise UserError(
                    f'Unpack quantity for {line.product_id.display_name} '
                    f'exceeds available quantity.'
                )
            if line.unpack_qty == line.quant_id.quantity:
                line.quant_id.write({
                    'package_id': False,
                    'location_id': self.destination_location_id.id,
                })
            else:
                self.env['stock.quant']._update_available_quantity(
                    product_id=line.product_id,
                    location_id=self.destination_location_id,
                    quantity=line.unpack_qty,
                    lot_id=line.lot_id or False,
                )
                line.quant_id.quantity -= line.unpack_qty
        remaining = sum(self.lpn_id.contained_quant_ids.mapped('quantity'))
        if remaining <= 0:
            self.lpn_id.write({'lpn_state': 'empty'})
        self.lpn_id.message_post(
            body=f'<b>Partial Unpack</b> to {self.destination_location_id.complete_name}.',
            message_type='notification',
        )
        return {'type': 'ir.actions.act_window_close'}
