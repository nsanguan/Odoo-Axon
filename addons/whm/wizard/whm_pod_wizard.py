# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Proof of Delivery (POD) wizard — confirm LPN delivery from truck."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class WhmPodWizard(models.TransientModel):
    _name = 'whm.pod.wizard'
    _description = 'WHM Proof of Delivery Wizard'

    lpn_id = fields.Many2one(
        'stock.package',
        string='LPN',
        required=True,
        domain=[('is_lpn', '=', True), ('lpn_state', '=', 'on_truck')],
    )
    batch_id = fields.Many2one(
        'stock.picking.batch',
        string='Logistics Trip',
        required=True,
    )
    pod_notes = fields.Text('Delivery Notes', help='Condition remarks, short delivery details, etc.')
    pod_date = fields.Datetime('Delivery Date/Time', default=fields.Datetime.now)
    recipient_name = fields.Char('Recipient Name')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ctx = self.env.context
        lpn_id = ctx.get('default_lpn_id')
        batch_id = ctx.get('default_batch_id')
        if lpn_id:
            res['lpn_id'] = lpn_id
        if batch_id:
            res['batch_id'] = batch_id
        return res

    def action_confirm_delivery(self):
        """Confirm LPN delivery: ship the LPN and update batch POD fields."""
        self.ensure_one()
        lpn = self.lpn_id
        batch = self.batch_id

        if lpn.lpn_state != 'on_truck':
            raise UserError(f'LPN {lpn.name} is not currently on a truck (state: {lpn.lpn_state}).')
        if lpn not in batch.lpn_ids:
            raise UserError(f'LPN {lpn.name} is not assigned to trip {batch.name}.')

        # Ship the LPN
        lpn.action_ship()

        # Remove from batch
        batch.lpn_ids = batch.lpn_ids - lpn

        # Update delivery notes on batch
        note_prefix = f'\n{lpn.name}'
        if self.recipient_name:
            note_prefix += f' → {self.recipient_name}'
        note_line = note_prefix + (f': {self.pod_notes}' if self.pod_notes else ' — delivered')
        batch.pod_notes = (batch.pod_notes or '') + note_line

        # Mark batch POD complete when all LPNs delivered
        if not batch.lpn_ids:
            batch.write({
                'pod_signed': True,
                'pod_date': self.pod_date or fields.Datetime.now(),
                'arrival_date': self.pod_date or fields.Datetime.now(),
            })

        return {'type': 'ir.actions.act_window_close'}
