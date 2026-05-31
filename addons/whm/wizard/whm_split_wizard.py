# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Split one LPN into two: keep some quants in the source, move others to a new LPN."""
from odoo import api, fields, models
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)


class WhmLpnSplitWizardLine(models.TransientModel):
    _name = 'whm.lpn.split.wizard.line'
    _description = 'WHM LPN Split Wizard Line'

    wizard_id = fields.Many2one('whm.lpn.split.wizard', ondelete='cascade')
    quant_id = fields.Many2one('stock.quant', readonly=True)
    product_id = fields.Many2one(related='quant_id.product_id', readonly=True)
    lot_id = fields.Many2one(related='quant_id.lot_id', string='Lot/Serial', readonly=True)
    available_qty = fields.Float(related='quant_id.quantity', string='Total Qty', readonly=True)
    split_qty = fields.Float(
        'Qty to Split Out',
        digits='Product Unit of Measure',
        help='Quantity to move into the new (split) LPN. Remaining stays in source.',
    )
    uom_id = fields.Many2one(related='quant_id.product_uom_id', readonly=True)


class WhmLpnSplitWizard(models.TransientModel):
    _name = 'whm.lpn.split.wizard'
    _description = 'WHM LPN Split Wizard'

    lpn_id = fields.Many2one('stock.package', string='Source LPN', readonly=True)
    line_ids = fields.One2many('whm.lpn.split.wizard.line', 'wizard_id', string='Contents')
    new_lpn_name = fields.Char('New LPN Name', help='Leave empty to auto-generate.')
    split_weight_pct = fields.Float(
        'Weight split %',
        help='Percentage of tare weight assigned to the new LPN (0-100).',
        default=50.0,
    )
    split_volume_pct = fields.Float(
        'Volume split %',
        help='Percentage of volume assigned to the new LPN (0-100).',
        default=50.0,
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
                    'quant_id': q.id,
                    'split_qty': 0.0,
                })
                for q in lpn.contained_quant_ids.filtered(lambda q: q.quantity > 0)
            ]
        return res

    def action_split(self):
        self.ensure_one()

        lines_with_qty = self.line_ids.filtered(lambda l: l.split_qty > 0)
        if not lines_with_qty:
            raise UserError('Enter a quantity greater than 0 on at least one line to split.')

        for line in lines_with_qty:
            if line.split_qty >= line.quant_id.quantity:
                raise UserError(
                    f'Split quantity for {line.product_id.display_name} must be '
                    f'less than the total ({line.quant_id.quantity}). '
                    f'Use Move instead to transfer all contents.'
                )

        # Validate weight/volume split percentages
        if not (0 <= self.split_weight_pct <= 100):
            raise UserError('Weight split percentage must be between 0 and 100.')
        if not (0 <= self.split_volume_pct <= 100):
            raise UserError('Volume split percentage must be between 0 and 100.')

        # Create the new (split) LPN
        new_lpn_vals = {
            'is_lpn': True,
            'lpn_state': 'active',
            'location_id': self.lpn_id.location_id.id,
            'tare_weight': (self.lpn_id.tare_weight or 0.0) * self.split_weight_pct / 100.0,
            'volume': (self.lpn_id.volume or 0.0) * self.split_volume_pct / 100.0,
        }
        if self.new_lpn_name:
            new_lpn_vals['name'] = self.new_lpn_name
        new_lpn = self.env['stock.package'].create(new_lpn_vals)

        # Move selected quantities into new LPN
        for line in lines_with_qty:
            remaining = line.quant_id.quantity - line.split_qty
            # Create new quant for split portion
            self.env['stock.quant']._update_available_quantity(
                product_id=line.product_id,
                location_id=self.lpn_id.location_id,
                quantity=line.split_qty,
                lot_id=line.lot_id or False,
                package_id=new_lpn,
            )
            # Reduce original quant
            line.quant_id.quantity = remaining

        # Adjust source LPN physical dimensions
        self.lpn_id.tare_weight = max(
            0.0,
            (self.lpn_id.tare_weight or 0.0) * (1 - self.split_weight_pct / 100.0),
        )
        self.lpn_id.volume = max(
            0.0,
            (self.lpn_id.volume or 0.0) * (1 - self.split_volume_pct / 100.0),
        )

        _logger.info('LPN Split: %s split to new LPN %s', self.lpn_id.name, new_lpn.name)

        return {
            'type': 'ir.actions.act_window',
            'name': 'Split LPN',
            'res_model': 'stock.package',
            'res_id': new_lpn.id,
            'view_mode': 'form',
            'target': 'current',
        }
