# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Unload LPN Wizard — scan/select an LPN to unload from a logistics trip with
Proof of Delivery capture."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class WhmUnloadLpnWizard(models.TransientModel):
    _name = 'whm.unload.lpn.wizard'
    _description = 'WHM Unload LPN from Trip'

    batch_id = fields.Many2one(
        'stock.picking.batch',
        string='Trip',
        readonly=True,
        required=True,
    )
    lpn_name = fields.Char(
        'LPN Number / Scan',
        help='Scan or type the LPN number to unload.',
    )
    lpn_id = fields.Many2one(
        'stock.package',
        string='LPN to Unload',
        domain="[('batch_id', '=', batch_id), ('is_lpn', '=', True), ('lpn_state', '=', 'on_truck')]",
    )
    pod_notes = fields.Text(
        'Delivery Notes',
        help='Optional notes for Proof of Delivery.',
    )
    recipient_name = fields.Char('Received By', help='Name of person accepting delivery.')

    # ── computed summary fields ───────────────────────────────────────────────

    remaining_lpn_count = fields.Integer(
        'Remaining LPNs on Truck',
        compute='_compute_remaining',
    )

    @api.depends('batch_id', 'batch_id.lpn_ids')
    def _compute_remaining(self):
        for wiz in self:
            wiz.remaining_lpn_count = len(
                wiz.batch_id.lpn_ids.filtered(lambda l: l.lpn_state == 'on_truck')
            ) if wiz.batch_id else 0

    @api.onchange('lpn_name')
    def _onchange_lpn_name(self):
        self.lpn_id = False
        if self.lpn_name and self.batch_id:
            domain = [
                ('batch_id', '=', self.batch_id.id),
                ('is_lpn', '=', True),
                ('lpn_state', '=', 'on_truck'),
            ]
            lpn = self.env['stock.package'].search(
                domain + [('name', '=', self.lpn_name.strip())], limit=1
            )
            if not lpn:
                lpn = self.env['stock.package'].search(
                    domain + [('origin_ref', '=', self.lpn_name.strip())], limit=1
                )
            self.lpn_id = lpn

    def action_unload(self):
        """Unload the selected LPN — mark it shipped, record POD."""
        self.ensure_one()
        if not self.lpn_id:
            raise UserError('Please select or scan an LPN to unload.')

        batch = self.batch_id
        notes = ''
        if self.recipient_name:
            notes = f'Received by: {self.recipient_name}.'
        if self.pod_notes:
            notes = (notes + ' ' + self.pod_notes).strip()

        batch.action_unload_lpn(self.lpn_id.id, notes=notes)

        remaining = len(batch.lpn_ids.filtered(lambda l: l.lpn_state == 'on_truck'))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'LPN Delivered',
                'message': (
                    f'{self.lpn_id.name} marked as delivered. '
                    f'{remaining} LPN(s) remaining on truck.'
                ),
                'type': 'success',
                'sticky': False,
            },
        }
