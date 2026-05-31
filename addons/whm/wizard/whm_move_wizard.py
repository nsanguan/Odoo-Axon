# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Move LPN wizard — relocate an LPN (and all its contents) to a new location."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class WhmMoveWizard(models.TransientModel):
    _name = 'whm.move.wizard'
    _description = 'WHM Move LPN Wizard'

    lpn_id = fields.Many2one('stock.package', string='LPN', readonly=True)
    current_location_id = fields.Many2one(
        related='lpn_id.location_id',
        string='Current Location',
        readonly=True,
    )
    destination_location_id = fields.Many2one(
        'stock.location',
        string='Destination Location',
        required=True,
        domain=[('usage', '=', 'internal')],
    )
    use_auto_rack = fields.Boolean(
        'Use Auto-Rack Suggestion',
        default=True,
        help='Run the WHM scoring algorithm to suggest the best rack location.',
    )
    rack_suggestions = fields.Text(
        'Rack Suggestions',
        compute='_compute_rack_suggestions',
    )
    notes = fields.Text('Notes')

    @api.depends('lpn_id', 'use_auto_rack')
    def _compute_rack_suggestions(self):
        for wizard in self:
            if wizard.use_auto_rack and wizard.lpn_id:
                suggestions = self.env['stock.location'].whm_get_rack_suggestion(
                    wizard.lpn_id.id
                )
                if suggestions:
                    lines = [
                        f"#{i+1} {s['complete_name']} "
                        f"(score {s['score']}% | W:{s['weight_pct']}% V:{s['volume_pct']}% L:{s['lpn_pct']}%)"
                        for i, s in enumerate(suggestions)
                    ]
                    wizard.rack_suggestions = '\n'.join(lines)
                else:
                    wizard.rack_suggestions = 'No suitable locations found.'
            else:
                wizard.rack_suggestions = ''

    def action_move(self):
        self.ensure_one()
        lpn = self.lpn_id
        if not lpn.is_lpn:
            raise UserError('Selected package is not an LPN.')
        if lpn.lpn_state not in ('active', 'in_transit'):
            raise UserError(f'LPN {lpn.name} cannot be moved in state: {lpn.lpn_state}.')
        if not lpn.contained_quant_ids:
            raise UserError('This LPN is empty.')
        lpn.action_move_lpn_to_location(self.destination_location_id.id)
        return {'type': 'ir.actions.act_window_close'}
