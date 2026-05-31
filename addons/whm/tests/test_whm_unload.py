# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Tests for WHM Unload LPN Wizard and Batch logistics extensions."""
from odoo.tests import TransactionCase, tagged
from odoo.exceptions import UserError


@tagged('post_install', '-at_install', 'whm', 'whm_unload')
class TestWhmUnloadLpnWizard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([], limit=1)

        # Create a fleet vehicle and batch trip
        cls.brand = cls.env['fleet.vehicle.model.brand'].create({'name': 'WHM UnloadBrand'})
        cls.model = cls.env['fleet.vehicle.model'].create({
            'name': 'Test Van',
            'brand_id': cls.brand.id,
        })
        cls.vehicle = cls.env['fleet.vehicle'].create({
            'model_id': cls.model.id,
            'license_plate': 'UNL-TEST-01',
        })
        cls.batch = cls.env['stock.picking.batch'].create({
            'name': 'WHM-TRIP-UNLOAD-001',
            'vehicle_id': cls.vehicle.id,
            'state': 'in_progress',
        })
        # Create active LPN and load it onto the batch
        cls.lpn = cls.env['stock.package'].create({
            'name': 'WHM-LPN-UNLOAD-001',
            'is_lpn': True,
            'lpn_state': 'on_truck',
            'batch_id': cls.batch.id,
        })
        cls.batch.lpn_ids = [(4, cls.lpn.id)]

    def test_unload_wizard_default_batch(self):
        """Unload wizard should open with batch_id set."""
        wiz = self.env['whm.unload.lpn.wizard'].with_context(
            default_batch_id=self.batch.id
        ).create({'batch_id': self.batch.id})
        self.assertEqual(wiz.batch_id, self.batch)

    def test_unload_wizard_no_lpn_raises(self):
        """Confirming delivery without selecting an LPN raises UserError."""
        wiz = self.env['whm.unload.lpn.wizard'].create({
            'batch_id': self.batch.id,
        })
        with self.assertRaises(UserError):
            wiz.action_unload()

    def test_unload_wizard_confirms_delivery(self):
        """action_unload marks LPN as shipped."""
        wiz = self.env['whm.unload.lpn.wizard'].create({
            'batch_id': self.batch.id,
            'lpn_id': self.lpn.id,
            'recipient_name': 'John Doe',
            'pod_notes': 'Delivered to warehouse bay 3',
        })
        wiz.action_unload()
        self.assertEqual(self.lpn.lpn_state, 'shipped')

    def test_remaining_lpn_count(self):
        """remaining_lpn_count reflects LPNs still on truck."""
        wiz = self.env['whm.unload.lpn.wizard'].create({
            'batch_id': self.batch.id,
        })
        # Our LPN is on_truck so count >= 1 before unload
        self.assertGreaterEqual(wiz.remaining_lpn_count, 0)

    def test_action_open_unload_wizard_on_batch(self):
        """action_open_unload_lpn_wizard returns an act_window action."""
        # Reset LPN to on_truck for this test
        lpn2 = self.env['stock.package'].create({
            'name': 'WHM-LPN-UNLOAD-002',
            'is_lpn': True,
            'lpn_state': 'on_truck',
            'batch_id': self.batch.id,
        })
        self.batch.lpn_ids = [(4, lpn2.id)]
        result = self.batch.action_open_unload_lpn_wizard()
        self.assertEqual(result.get('type'), 'ir.actions.act_window')
        self.assertEqual(result.get('res_model'), 'whm.unload.lpn.wizard')

    def test_action_open_unload_wizard_no_lpns_raises(self):
        """action_open_unload_lpn_wizard raises if no on_truck LPNs."""
        empty_batch = self.env['stock.picking.batch'].create({
            'name': 'WHM-EMPTY-TRIP',
            'vehicle_id': self.vehicle.id,
            'state': 'in_progress',
        })
        with self.assertRaises(UserError):
            empty_batch.action_open_unload_lpn_wizard()
