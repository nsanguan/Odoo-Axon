# Part of WHM. See LICENSE file for full copyright and licensing details.
"""MRP Workorder extension for LPN-driven component consumption and FG packing."""
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class WhmWorkorder(models.Model):
    _inherit = 'mrp.workorder'

    lpn_consume_ids = fields.Many2many(
        'stock.package',
        'whm_workorder_consume_lpn_rel',
        'workorder_id',
        'lpn_id',
        string='Component LPNs',
        domain=[('is_lpn', '=', True), ('lpn_state', 'in', ('active', 'in_transit'))],
        help='LPNs scanned at the work center to consume as raw material.',
        copy=False,
    )
    lpn_fg_id = fields.Many2one(
        'stock.package',
        string='Finished Goods LPN',
        domain=[('is_lpn', '=', True)],
        copy=False,
        help='LPN assigned to finished goods produced by this workorder.',
    )
    lpn_fg_auto_print = fields.Boolean(
        'Auto-print FG Label',
        default=True,
        help='Automatically trigger label printing when finished goods are packed.',
    )

    # ────────────────────────────────────────────────────────────────────────
    # Component Consumption via LPN
    # ────────────────────────────────────────────────────────────────────────

    def action_consume_lpn(self, lpn_id=None):
        """Consume all quants in one or more LPNs as raw material for this workorder."""
        self.ensure_one()
        if self.state not in ('ready', 'progress'):
            raise UserError('Workorder must be in Ready or In Progress to consume LPNs.')

        lpns = self.env['stock.package'].browse(lpn_id) if lpn_id else self.lpn_consume_ids
        if not lpns:
            raise UserError('No LPNs selected for consumption.')

        lpns = lpns.filtered(lambda l: l.is_lpn and l.lpn_state in ('active', 'in_transit'))
        if not lpns:
            raise UserError('Selected LPNs are not in an active state for consumption.')

        consumed_lpns = self.env['stock.package']
        for lpn in lpns:
            for move in self.move_raw_ids.filtered(lambda m: m.state not in ('done', 'cancel')):
                for ml in move.move_line_ids.filtered(lambda l: not l.picked):
                    matching = lpn.contained_quant_ids.filtered(
                        lambda q: q.product_id == ml.product_id and q.lot_id == ml.lot_id
                    )
                    if matching:
                        ml.write({'picked': True, 'package_id': lpn.id})
            remaining = sum(lpn.contained_quant_ids.mapped('quantity'))
            if remaining <= 0:
                lpn.write({'lpn_state': 'empty'})
                consumed_lpns |= lpn

        if consumed_lpns:
            self.lpn_consume_ids = [Command.unlink(lpn.id) for lpn in consumed_lpns]

        self.message_post(
            body=(
                f'<b>LPN Consumption</b><br/>'
                f'Consumed: {", ".join(consumed_lpns.mapped("name")) or "none"}'
            ),
            message_type='notification',
        )

    # ────────────────────────────────────────────────────────────────────────
    # Finished Goods LPN Generation
    # ────────────────────────────────────────────────────────────────────────

    def action_pack_finished_goods(self):
        """Create (or reuse) a finished goods LPN and pack all finished move lines into it."""
        self.ensure_one()
        if not self.lpn_fg_id:
            lpn = self.env['stock.package'].create({
                'is_lpn': True,
                'lpn_state': 'active',
            })
            self.lpn_fg_id = lpn
        else:
            lpn = self.lpn_fg_id

        fg_lines = self.production_id.move_finished_ids.move_line_ids.filtered(
            lambda ml: ml.state not in ('done', 'cancel') and not ml.result_package_id
        )
        if fg_lines:
            fg_lines.write({'result_package_id': lpn.id})

        self.message_post(
            body=f'<b>Finished Goods LPN</b>: {lpn.name} created and packed.',
            message_type='notification',
        )
        if self.lpn_fg_auto_print:
            return self._trigger_lpn_label_print(lpn)
        return True

    def _trigger_lpn_label_print(self, lpn):
        """Trigger label printing. Override to connect to your label printer."""
        return {'type': 'ir.actions.act_window_close'}

    # ── Override button_finish to auto-pack FG LPN ────────────────────────────

    def button_finish(self):
        result = super().button_finish()
        for wo in self.filtered(lambda w: w.lpn_fg_auto_print and not w.lpn_fg_id):
            wo.action_pack_finished_goods()
        return result
