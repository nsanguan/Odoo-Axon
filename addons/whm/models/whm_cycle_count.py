# Part of WHM. See LICENSE file for full copyright and licensing details.
"""WHM Cycle Count — LPN-aware physical inventory management.

Cycle counts target a specific storage location (rack/zone), enumerate all
LPNs and loose quants present, compare physical counts against system quantities,
and post adjustments back via `stock.quant._apply_inventory()`.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)


class WhmCycleCount(models.Model):
    _name = 'whm.cycle.count'
    _description = 'WHM Cycle Count'
    _order = 'scheduled_date desc, id desc'
    _rec_name = 'name'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(
        'Reference',
        required=True,
        copy=False,
        default=lambda self: self.env['ir.sequence'].next_by_code('whm.cycle.count') or '/',
    )
    location_id = fields.Many2one(
        'stock.location',
        string='Location',
        required=True,
        domain=[('usage', '=', 'internal')],
        index=True,
    )
    state = fields.Selection(
        selection=[
            ('draft', 'Draft'),
            ('in_progress', 'In Progress'),
            ('done', 'Done'),
            ('cancelled', 'Cancelled'),
        ],
        default='draft',
        string='Status',
        index=True,
        copy=False,
    )
    scheduled_date = fields.Date('Scheduled Date', default=fields.Date.today)
    done_date = fields.Datetime('Completion Date', readonly=True, copy=False)
    responsible_id = fields.Many2one(
        'res.users',
        string='Responsible',
        default=lambda self: self.env.user,
        index=True,
    )
    company_id = fields.Many2one(
        'res.company',
        related='location_id.company_id',
        store=True,
        index=True,
    )
    note = fields.Text('Notes')

    line_ids = fields.One2many(
        'whm.cycle.count.line',
        'cycle_count_id',
        string='Count Lines',
    )
    line_count = fields.Integer(compute='_compute_line_count', string='# Lines')
    discrepancy_count = fields.Integer(compute='_compute_line_count', string='# Discrepancies')

    @api.depends('line_ids', 'line_ids.state')
    def _compute_line_count(self):
        for cc in self:
            cc.line_count = len(cc.line_ids)
            cc.discrepancy_count = len(cc.line_ids.filtered(lambda l: l.difference_qty != 0.0))

    # ────────────────────────────────────────────────────────────────────────
    # Actions
    # ────────────────────────────────────────────────────────────────────────

    def action_start(self):
        """Generate count lines from current quants in the location."""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError('Cycle count has already been started.')

        # Remove old lines if any
        self.line_ids.unlink()

        quants = self.env['stock.quant'].search([
            ('location_id', '=', self.location_id.id),
            ('quantity', '>', 0),
        ])
        lines = []
        for quant in quants:
            lines.append({
                'cycle_count_id': self.id,
                'product_id': quant.product_id.id,
                'lot_id': quant.lot_id.id if quant.lot_id else False,
                'package_id': quant.package_id.id if quant.package_id else False,
                'quant_id': quant.id,
                'expected_qty': quant.quantity,
                'counted_qty': quant.quantity,   # default to system qty; operator updates
            })
        if not lines:
            raise UserError(
                f'No stock found at {self.location_id.complete_name}. '
                f'Ensure the location has inventory before starting a cycle count.'
            )
        self.env['whm.cycle.count.line'].create(lines)
        self.write({'state': 'in_progress'})
        _logger.info('Cycle count %s started: %d lines at %s', self.name, len(lines), self.location_id.complete_name)

    def action_validate(self):
        """Post inventory adjustments for all lines with discrepancies."""
        self.ensure_one()
        if self.state != 'in_progress':
            raise UserError('Only in-progress cycle counts can be validated.')

        discrepant = self.line_ids.filtered(lambda l: abs(l.difference_qty) > 0.001)
        if discrepant:
            for line in discrepant:
                # Apply adjustment via stock.quant
                quant = line.quant_id
                if quant.exists():
                    quant.sudo().inventory_quantity = line.counted_qty
                    quant.sudo().action_apply_inventory()
                _logger.info(
                    'Cycle count %s: adjusted %s %s by %+.4f',
                    self.name,
                    line.product_id.display_name,
                    f'[{line.lot_id.name}]' if line.lot_id else '',
                    line.difference_qty,
                )

        self.write({
            'state': 'done',
            'done_date': fields.Datetime.now(),
        })
        self.line_ids.write({'state': 'done'})

    def action_refresh_lines(self):
        """Refresh expected quantities from current quants (for in-progress counts)."""
        self.ensure_one()
        if self.state not in ('in_progress',):
            raise UserError('Only in-progress cycle counts can be refreshed.')
        quants = self.env['stock.quant'].search([
            ('location_id', '=', self.location_id.id),
            ('quantity', '>', 0),
        ])
        existing = {line.quant_id.id: line for line in self.line_ids if line.quant_id}
        for quant in quants:
            if quant.id in existing:
                existing[quant.id].expected_qty = quant.quantity
            else:
                self.env['whm.cycle.count.line'].create({
                    'cycle_count_id': self.id,
                    'product_id': quant.product_id.id,
                    'lot_id': quant.lot_id.id if quant.lot_id else False,
                    'package_id': quant.package_id.id if quant.package_id else False,
                    'quant_id': quant.id,
                    'expected_qty': quant.quantity,
                    'counted_qty': 0.0,
                    'state': 'pending',
                })
        # Remove lines whose quant has disappeared
        active_ids = quants.ids
        self.line_ids.filtered(
            lambda l: l.quant_id and l.quant_id.id not in active_ids
        ).unlink()

    def action_cancel(self):
        self.ensure_one()
        if self.state == 'done':
            raise UserError('A completed cycle count cannot be cancelled.')
        self.write({'state': 'cancelled'})
        self.line_ids.write({'state': 'cancelled'})

    def action_reset_to_draft(self):
        self.ensure_one()
        if self.state != 'cancelled':
            raise UserError('Only cancelled cycle counts can be reset.')
        self.write({'state': 'draft'})
        self.line_ids.unlink()


class WhmCycleCountLine(models.Model):
    _name = 'whm.cycle.count.line'
    _description = 'WHM Cycle Count Line'
    _order = 'cycle_count_id, package_id, product_id'

    cycle_count_id = fields.Many2one(
        'whm.cycle.count',
        required=True,
        ondelete='cascade',
        index=True,
    )
    quant_id = fields.Many2one(
        'stock.quant',
        string='Source Quant',
        ondelete='set null',
        index=True,
    )
    product_id = fields.Many2one('product.product', required=True, index=True)
    lot_id = fields.Many2one('stock.lot', string='Lot/Serial')
    package_id = fields.Many2one(
        'stock.package',
        string='Package/LPN',
        domain=[('is_lpn', '=', True)],
    )
    is_lpn_line = fields.Boolean(compute='_compute_is_lpn_line', store=True)

    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit', readonly=True)
    expected_qty = fields.Float(
        'System Qty',
        digits='Product Unit of Measure',
        readonly=True,
    )
    counted_qty = fields.Float(
        'Physical Count',
        digits='Product Unit of Measure',
    )
    difference_qty = fields.Float(
        'Difference',
        compute='_compute_difference',
        store=True,
        digits='Product Unit of Measure',
    )
    state = fields.Selection(
        selection=[
            ('pending', 'Pending'),
            ('counted', 'Counted'),
            ('done', 'Done'),
            ('cancelled', 'Cancelled'),
        ],
        default='pending',
        index=True,
    )

    @api.depends('package_id', 'package_id.is_lpn')
    def _compute_is_lpn_line(self):
        for line in self:
            line.is_lpn_line = bool(line.package_id and line.package_id.is_lpn)

    @api.depends('expected_qty', 'counted_qty')
    def _compute_difference(self):
        for line in self:
            line.difference_qty = line.counted_qty - line.expected_qty

    @api.onchange('counted_qty')
    def _onchange_counted_qty(self):
        if self.counted_qty != self.expected_qty:
            self.state = 'counted'
