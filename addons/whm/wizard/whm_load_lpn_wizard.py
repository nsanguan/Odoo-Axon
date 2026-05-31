# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Load LPN Wizard — scan/enter an LPN name to load it onto a logistics trip."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class WhmLoadLpnWizard(models.TransientModel):
    _name = 'whm.load.lpn.wizard'
    _description = 'WHM Load LPN onto Trip'

    batch_id = fields.Many2one('stock.picking.batch', string='Trip', readonly=True)
    lpn_name = fields.Char('LPN Number', required=True, help='Scan or type the LPN number.')
    lpn_id = fields.Many2one('stock.package', string='LPN', readonly=True)

    @api.onchange('lpn_name')
    def _onchange_lpn_name(self):
        self.lpn_id = False
        if self.lpn_name:
            lpn = self.env['stock.package'].search([
                ('name', '=', self.lpn_name.strip()),
                ('is_lpn', '=', True),
            ], limit=1)
            if not lpn:
                lpn = self.env['stock.package'].search([
                    ('origin_ref', '=', self.lpn_name.strip()),
                    ('is_lpn', '=', True),
                ], limit=1)
            self.lpn_id = lpn

    def action_load(self):
        self.ensure_one()
        if not self.lpn_id:
            # Try one more lookup in case onchange didn't fire
            lpn = self.env['stock.package'].search([
                '|',
                ('name', '=', (self.lpn_name or '').strip()),
                ('origin_ref', '=', (self.lpn_name or '').strip()),
                ('is_lpn', '=', True),
            ], limit=1)
            if not lpn:
                raise UserError(f'LPN "{self.lpn_name}" not found.')
            self.lpn_id = lpn

        batch = self.batch_id
        if not batch:
            raise UserError('No trip associated.')

        batch.action_load_lpn(self.lpn_id.id)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'LPN Loaded',
                'message': f'{self.lpn_id.name} loaded onto trip {batch.name}.',
                'type': 'success',
                'sticky': False,
            },
        }
