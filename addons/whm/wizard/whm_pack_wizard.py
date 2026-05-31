# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Pack wizard — select loose quants from a location and pack into an LPN."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class WhmPackWizardLine(models.TransientModel):
    _name = 'whm.pack.wizard.line'
    _description = 'WHM Pack Wizard Line'

    wizard_id = fields.Many2one('whm.pack.wizard', ondelete='cascade', required=True)
    quant_id = fields.Many2one('stock.quant', string='Stock', readonly=True, required=True)
    product_id = fields.Many2one(related='quant_id.product_id', readonly=True)
    lot_id = fields.Many2one(related='quant_id.lot_id', string='Lot/Serial', readonly=True)
    uom_id = fields.Many2one(related='quant_id.product_uom_id', readonly=True)
    available_qty = fields.Float(
        related='quant_id.quantity', string='Available', readonly=True,
        digits='Product Unit of Measure',
    )
    pack_qty = fields.Float(
        'Qty to Pack', digits='Product Unit of Measure', default=0.0,
    )
    selected = fields.Boolean('Pack', default=False)


class WhmPackWizard(models.TransientModel):
    _name = 'whm.pack.wizard'
    _description = 'WHM Pack into LPN Wizard'

    lpn_id = fields.Many2one(
        'stock.package', string='Target LPN', readonly=True, required=True,
    )
    source_location_id = fields.Many2one(
        'stock.location',
        string='Source Location',
        required=True,
        domain=[('usage', '=', 'internal')],
        help='Location from which to pull loose (unpackaged) stock.',
    )
    line_ids = fields.One2many('whm.pack.wizard.line', 'wizard_id', string='Loose Stock')

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        lpn_id = self.env.context.get('default_lpn_id')
        if lpn_id:
            lpn = self.env['stock.package'].browse(lpn_id)
            res['lpn_id'] = lpn.id
            if lpn.location_id:
                res['source_location_id'] = lpn.location_id.id
        return res

    # ── Onchange ──────────────────────────────────────────────────────────────

    @api.onchange('source_location_id')
    def _onchange_source_location(self):
        """Reload lines when the source location changes."""
        self.line_ids = [(5,)]
        if not self.source_location_id:
            return
        # Find quants at this location that are NOT already in a package
        quants = self.env['stock.quant'].search([
            ('location_id', '=', self.source_location_id.id),
            ('package_id', '=', False),
            ('quantity', '>', 0),
        ], order='product_id, lot_id')
        self.line_ids = [
            (0, 0, {
                'quant_id': q.id,
                'pack_qty': q.quantity,
                'selected': False,
            })
            for q in quants
        ]

    # ── Action ────────────────────────────────────────────────────────────────

    def action_pack(self):
        self.ensure_one()
        selected = self.line_ids.filtered(lambda l: l.selected and l.pack_qty > 0)
        if not selected:
            raise UserError('Select at least one line with a quantity greater than 0.')

        lpn = self.lpn_id
        if lpn.lpn_state == 'shipped':
            raise UserError(f'LPN {lpn.name} has been shipped and cannot receive new contents.')

        for line in selected:
            if line.pack_qty > line.quant_id.quantity:
                raise UserError(
                    f'Pack quantity for {line.product_id.display_name} '
                    f'({line.pack_qty}) exceeds available ({line.quant_id.quantity}).'
                )
            if line.pack_qty == line.quant_id.quantity:
                # Move entire quant into the LPN
                line.quant_id.write({'package_id': lpn.id})
            else:
                # Partial — reduce source quant and create/increment quant inside LPN
                line.quant_id.quantity -= line.pack_qty
                self.env['stock.quant']._update_available_quantity(
                    product_id=line.product_id,
                    location_id=self.source_location_id,
                    quantity=line.pack_qty,
                    lot_id=line.lot_id or False,
                    package_id=lpn,
                )

        # If the LPN was empty/draft, activate it
        if lpn.lpn_state in ('draft', 'empty', False):
            lpn.write({'lpn_state': 'active'})

        return {'type': 'ir.actions.act_window_close'}
