# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Auto Racking configuration — one record per warehouse defines the putaway zone
from which rack candidates are selected by the scoring algorithm."""
from odoo import fields, models
from odoo.exceptions import UserError


class WhmAutoRackConfig(models.Model):
    _name = 'whm.auto.rack.config'
    _description = 'WHM Auto Racking Configuration'
    _rec_names_search = ['warehouse_id']

    warehouse_id = fields.Many2one(
        'stock.warehouse',
        string='Warehouse',
        required=True,
        ondelete='cascade',
    )
    putaway_zone_id = fields.Many2one(
        'stock.location',
        string='Putaway Zone',
        required=True,
        domain=[('usage', '=', 'internal')],
        help='Root location searched for rack candidates during Auto-Racking.',
    )
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company',
        related='warehouse_id.company_id',
        store=True,
        index=True,
    )

    _whm_auto_rack_config_uniq = models.UniqueIndex(
        '(warehouse_id) WHERE active IS TRUE',
        'Only one active Auto-Rack config per warehouse is allowed.',
    )

    def action_test_suggestion(self):
        """Open location list showing ranked rack suggestions for a sample LPN.

        Finds the most recently modified LPN in the putaway zone and runs the
        scoring algorithm, returning an act_window over the top locations.
        """
        self.ensure_one()
        # Find a suitable LPN to test with
        lpn = self.env['stock.package'].search([
            ('is_lpn', '=', True),
            ('lpn_state', 'in', ['draft', 'active']),
        ], order='write_date desc', limit=1)
        if not lpn:
            raise UserError(
                'No LPN found to test with. Create or activate at least one LPN first.'
            )
        # Run the suggestion algorithm using the putaway zone
        suggestions = self.putaway_zone_id.whm_get_rack_suggestion(
            lpn.id, putaway_location_id=self.putaway_zone_id.id
        )
        if not suggestions:
            raise UserError(
                f'No rack candidates found in zone "{self.putaway_zone_id.complete_name}". '
                f'Ensure the zone has internal sub-locations with a Storage Category.'
            )
        location_ids = [s['location_id'] for s in suggestions]
        return {
            'type': 'ir.actions.act_window',
            'name': f'Rack Suggestions for {lpn.name}',
            'res_model': 'stock.location',
            'view_mode': 'list,form',
            'domain': [('id', 'in', location_ids)],
            'context': {
                'create': False,
                'whm_suggestion_lpn': lpn.id,
                'whm_suggestion_scores': {str(s['location_id']): s['score'] for s in suggestions},
            },
        }
