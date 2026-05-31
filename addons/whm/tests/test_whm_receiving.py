# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Tests for GRN Pack Wizard and Load LPN Wizard."""
from odoo.tests import TransactionCase, tagged
from odoo.exceptions import UserError


@tagged('post_install', '-at_install', 'whm')
class TestWhmReceivingWizards(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([], limit=1)
        cls.stock_location = cls.warehouse.lot_stock_id
        cls.supplier_location = cls.env.ref('stock.stock_location_suppliers')
        cls.customer_location = cls.env.ref('stock.stock_location_customers')

        cls.product = cls.env['product.product'].create({
            'name': 'GRN Test Product',
            'type': 'consu',
            'is_storable': True,
        })

        # Receipt picking type
        cls.receipt_type = cls.warehouse.in_type_id

    def _make_receipt(self, qty=10.0):
        """Create a confirmed receipt picking."""
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.receipt_type.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'move_ids': [(0, 0, {
                'product_id': self.product.id,
                'product_uom_qty': qty,
                'product_uom': self.product.uom_id.id,
                'location_id': self.supplier_location.id,
                'location_dest_id': self.stock_location.id,
            })],
        })
        picking.action_confirm()
        picking.action_assign()
        return picking

    # ── GRN Pack Wizard ───────────────────────────────────────────────────────

    def test_grn_wizard_assigns_lpn_to_move_lines(self):
        """GRN wizard should assign result_package_id to selected move lines."""
        picking = self._make_receipt(qty=10.0)
        move_lines = picking.move_line_ids.filtered(
            lambda ml: ml.state not in ('done', 'cancel') and not ml.result_package_id
        )
        self.assertTrue(move_lines, 'Receipt should have ready move lines')
        wizard = self.env['whm.grn.pack.wizard'].with_context(
            default_picking_id=picking.id
        ).create({
            'picking_id': picking.id,
            'create_new_lpn': True,
            'line_ids': [(0, 0, {
                'move_line_id': move_lines[0].id,
                'selected': True,
            })],
        })
        wizard.action_assign_lpn()
        # Move line should now have a result_package_id
        self.assertTrue(move_lines[0].result_package_id, 'Move line should have LPN assigned')
        self.assertTrue(move_lines[0].result_package_id.is_lpn)

    def test_grn_wizard_reuses_existing_lpn(self):
        """Wizard with create_new_lpn=False should use the provided lpn_id."""
        picking = self._make_receipt(qty=5.0)
        move_lines = picking.move_line_ids[:1]
        existing_lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        wizard = self.env['whm.grn.pack.wizard'].create({
            'picking_id': picking.id,
            'create_new_lpn': False,
            'lpn_id': existing_lpn.id,
            'line_ids': [(0, 0, {
                'move_line_id': move_lines[0].id,
                'selected': True,
            })],
        })
        wizard.action_assign_lpn()
        self.assertEqual(move_lines[0].result_package_id.id, existing_lpn.id)

    def test_grn_wizard_no_selection_raises(self):
        """Confirming with no lines selected should raise."""
        picking = self._make_receipt(qty=5.0)
        move_lines = picking.move_line_ids[:1]
        wizard = self.env['whm.grn.pack.wizard'].create({
            'picking_id': picking.id,
            'create_new_lpn': True,
            'line_ids': [(0, 0, {
                'move_line_id': move_lines[0].id,
                'selected': False,
            })],
        })
        with self.assertRaises(UserError):
            wizard.action_assign_lpn()

    def test_grn_default_get_loads_move_lines(self):
        """default_get should pre-populate line_ids from picking move lines."""
        picking = self._make_receipt(qty=8.0)
        defaults = self.env['whm.grn.pack.wizard'].with_context(
            default_picking_id=picking.id
        ).default_get(['picking_id', 'line_ids'])
        self.assertIn('line_ids', defaults)
        self.assertTrue(len(defaults['line_ids']) > 0)

    # ── Load LPN Wizard ───────────────────────────────────────────────────────

    def _make_batch_with_vehicle(self):
        vehicle = self.env['fleet.vehicle'].search([], limit=1)
        if not vehicle:
            brand = self.env['fleet.vehicle.model.brand'].create({'name': 'Test Brand'})
            model = self.env['fleet.vehicle.model'].create({
                'name': 'Test Model', 'brand_id': brand.id,
            })
            vehicle = self.env['fleet.vehicle'].create({
                'model_id': model.id,
                'license_plate': 'WHM-TEST-01',
            })
        batch = self.env['stock.picking.batch'].create({
            'name': 'WHM Test Trip',
            'vehicle_id': vehicle.id,
            'state': 'in_progress',
        })
        return batch, vehicle

    def test_load_lpn_wizard_finds_lpn_by_name(self):
        """Wizard should find LPN by name via onchange."""
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        batch, _ = self._make_batch_with_vehicle()
        wizard = self.env['whm.load.lpn.wizard'].new({
            'batch_id': batch.id,
            'lpn_name': lpn.name,
        })
        wizard._onchange_lpn_name()
        self.assertEqual(wizard.lpn_id.id, lpn.id)

    def test_load_lpn_wizard_not_found_raises(self):
        """Loading an LPN name that doesn't exist should raise."""
        batch, _ = self._make_batch_with_vehicle()
        wizard = self.env['whm.load.lpn.wizard'].create({
            'batch_id': batch.id,
            'lpn_name': 'NONEXISTENT-LPN-999',
        })
        with self.assertRaises(UserError):
            wizard.action_load()

    def test_picking_has_grn_wizard_method(self):
        """stock.picking should have action_open_grn_pack_wizard method."""
        picking = self._make_receipt()
        result = picking.action_open_grn_pack_wizard()
        self.assertEqual(result['res_model'], 'whm.grn.pack.wizard')
        self.assertEqual(result['context']['default_picking_id'], picking.id)

    def test_batch_has_load_lpn_wizard_method(self):
        """stock.picking.batch should have action_open_load_lpn_wizard method."""
        batch, _ = self._make_batch_with_vehicle()
        result = batch.action_open_load_lpn_wizard()
        self.assertEqual(result['res_model'], 'whm.load.lpn.wizard')
        self.assertEqual(result['context']['default_batch_id'], batch.id)
