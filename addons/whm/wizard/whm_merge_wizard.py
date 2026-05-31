# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Merge multiple LPNs into a single target LPN."""
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
import logging

_logger = logging.getLogger(__name__)


class WhmLpnMergeWizard(models.TransientModel):
    _name = 'whm.lpn.merge.wizard'
    _description = 'WHM LPN Merge Wizard'

    source_lpn_ids = fields.Many2many(
        'stock.package',
        'whm_merge_wizard_source_rel',
        'wizard_id',
        'lpn_id',
        string='Source LPNs',
        domain=[('is_lpn', '=', True)],
    )
    target_lpn_id = fields.Many2one(
        'stock.package',
        string='Target LPN',
        domain=[('is_lpn', '=', True)],
        help='All contents will be consolidated into this LPN. '
             'Leave empty to use the first source LPN.',
    )
    create_new_target = fields.Boolean(
        'Create New Target LPN',
        default=False,
        help='If checked, a new LPN is auto-generated as the merge target.',
    )

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        active_ids = self.env.context.get('active_ids', [])
        if active_ids:
            lpns = self.env['stock.package'].browse(active_ids).filtered('is_lpn')
            res['source_lpn_ids'] = [Command.set(lpns.ids)]
        return res

    @api.onchange('source_lpn_ids')
    def _onchange_source_lpn_ids(self):
        """Auto-set first source as target if not creating a new one."""
        if not self.create_new_target and self.source_lpn_ids and not self.target_lpn_id:
            self.target_lpn_id = self.source_lpn_ids[0]

    def action_merge(self):
        self.ensure_one()

        sources = self.source_lpn_ids.filtered(
            lambda l: l.is_lpn and l.lpn_state in ('active', 'in_transit', 'empty', 'draft')
        )
        if len(sources) < 2:
            raise UserError('Select at least two LPNs in a valid state to merge.')

        locations = sources.mapped('location_id')
        if len(locations) > 1:
            raise UserError('All LPNs must be in the same location to merge.')

        # Determine target LPN
        if self.create_new_target:
            target = self.env['stock.package'].create({
                'is_lpn': True,
                'lpn_state': 'active',
                'location_id': locations[:1].id if locations else False,
            })
        elif self.target_lpn_id:
            target = self.target_lpn_id
            if target not in sources:
                raise UserError('Target LPN must be one of the source LPNs.')
        else:
            target = sources[0]

        # Move all quants from other sources to target
        merged_names = []
        for lpn in sources:
            if lpn == target:
                continue
            quants = lpn.contained_quant_ids
            if quants:
                quants.write({'package_id': target.id})
            # Merge physical dimensions
            target.tare_weight += lpn.tare_weight or 0.0
            target.volume += lpn.volume or 0.0
            lpn.write({'lpn_state': 'empty'})
            merged_names.append(lpn.name)

        target.write({'lpn_state': 'active'})
        _logger.info('LPN Merge: %s consolidated into %s', ', '.join(merged_names), target.name)

        return {
            'type': 'ir.actions.act_window',
            'name': 'Merged LPN',
            'res_model': 'stock.package',
            'res_id': target.id,
            'view_mode': 'form',
            'target': 'current',
        }
