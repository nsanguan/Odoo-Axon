# Part of WHM. See LICENSE file for full copyright and licensing details.
"""GRN Pack Wizard — assign move lines in a receipt picking to an LPN before validation."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class WhmGrnPackWizardLine(models.TransientModel):
    _name = 'whm.grn.pack.wizard.line'
    _description = 'WHM GRN Pack Wizard Line'

    wizard_id = fields.Many2one('whm.grn.pack.wizard', ondelete='cascade', required=True)
    move_line_id = fields.Many2one('stock.move.line', string='Move Line', readonly=True)
    product_id = fields.Many2one(related='move_line_id.product_id', readonly=True)
    lot_id = fields.Many2one(related='move_line_id.lot_id', string='Lot/Serial', readonly=True)
    uom_id = fields.Many2one(related='move_line_id.product_uom_id', readonly=True)
    reserved_qty = fields.Float(
        related='move_line_id.quantity', string='Reserved Qty', readonly=True,
        digits='Product Unit of Measure',
    )
    selected = fields.Boolean('Pack', default=True)


class WhmGrnPackWizard(models.TransientModel):
    _name = 'whm.grn.pack.wizard'
    _description = 'WHM GRN Pack Wizard'

    picking_id = fields.Many2one('stock.picking', string='Receipt', readonly=True)
    create_new_lpn = fields.Boolean('Create New LPN', default=True)
    lpn_id = fields.Many2one(
        'stock.package',
        string='Existing LPN',
        domain=[('is_lpn', '=', True), ('lpn_state', 'not in', ('shipped',))],
        help='Leave empty to create a new LPN automatically.',
    )
    line_ids = fields.One2many('whm.grn.pack.wizard.line', 'wizard_id', string='Move Lines')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        picking_id = self.env.context.get('default_picking_id')
        if picking_id:
            picking = self.env['stock.picking'].browse(picking_id)
            res['picking_id'] = picking.id
            eligible = picking.move_line_ids.filtered(
                lambda ml: ml.state not in ('done', 'cancel') and not ml.result_package_id
            )
            res['line_ids'] = [
                (0, 0, {'move_line_id': ml.id, 'selected': True})
                for ml in eligible
            ]
        return res

    @api.onchange('create_new_lpn')
    def _onchange_create_new_lpn(self):
        if self.create_new_lpn:
            self.lpn_id = False

    def _get_or_create_lpn(self):
        if self.create_new_lpn or not self.lpn_id:
            lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
            return lpn
        lpn = self.lpn_id
        if lpn.lpn_state == 'shipped':
            raise UserError(f'LPN {lpn.name} has been shipped and cannot receive goods.')
        return lpn

    def action_assign_lpn(self):
        """Assign the result LPN to selected move lines (before picking validation)."""
        self.ensure_one()
        selected = self.line_ids.filtered('selected')
        if not selected:
            raise UserError('Select at least one move line to pack.')
        lpn = self._get_or_create_lpn()
        selected.mapped('move_line_id').write({'result_package_id': lpn.id})
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'LPN Assigned',
                'message': f'{len(selected)} line(s) assigned to {lpn.name}.',
                'type': 'success',
                'sticky': False,
            },
        }
