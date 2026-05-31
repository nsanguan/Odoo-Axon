# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Tests for WHM batch logistics: truck loading, departure, and POD unloading."""
from odoo.tests import TransactionCase, tagged
from odoo.exceptions import UserError


@tagged('post_install', '-at_install', 'whm')
class TestWhmBatchLogistics(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([], limit=1)
        cls.stock_location = cls.warehouse.lot_stock_id

        cls.product = cls.env['product.product'].create({
            'name': 'Logistics Test Product',
            'type': 'consu',
            'is_storable': True,
        })

        # Create a fleet vehicle for truck assignment
        cls.vehicle = cls.env['fleet.vehicle'].create({
            'name': 'Test Truck 01',
            'model_id': cls.env['fleet.vehicle.model'].search([], limit=1).id or
                cls.env['fleet.vehicle.model'].create({
                    'name': 'Test Model',
                    'brand_id': cls.env['fleet.vehicle.model.brand'].create({'name': 'Test Brand'}).id,
                }).id,
            'license_plate': 'WHM-001',
        })

        # Create and seed an LPN
        cls.lpn = cls.env['stock.package'].create({
            'is_lpn': True,
            'lpn_state': 'active',
        })
        cls.env['stock.quant'].sudo()._update_available_quantity(
            cls.product, cls.stock_location, 20.0, package_id=cls.lpn
        )

    def _make_batch(self):
        """Create a confirmed picking batch (trip) with vehicle."""
        batch = self.env['stock.picking.batch'].create({
            'name': 'Test Trip',
            'vehicle_id': self.vehicle.id,
            'state': 'in_progress',
        })
        return batch

    # ── LPN Loading ───────────────────────────────────────────────────────────

    def test_load_lpn_sets_on_truck(self):
        """Loading an LPN should set its state to on_truck and link it."""
        self.lpn.write({'lpn_state': 'active'})
        batch = self._make_batch()
        batch.action_load_lpn(self.lpn.id)
        self.assertEqual(self.lpn.lpn_state, 'on_truck')
        self.assertIn(self.lpn, batch.lpn_ids)

    def test_load_lpn_updates_fleet_vehicle(self):
        """Loading should set fleet_vehicle_id on the LPN."""
        self.lpn.write({'lpn_state': 'active', 'fleet_vehicle_id': False})
        batch = self._make_batch()
        batch.action_load_lpn(self.lpn.id)
        self.assertEqual(self.lpn.fleet_vehicle_id.id, self.vehicle.id)

    def test_load_lpn_requires_confirmed_batch(self):
        """Loading onto a draft batch should raise."""
        self.lpn.write({'lpn_state': 'active'})
        batch = self.env['stock.picking.batch'].create({
            'name': 'Draft Trip',
            'vehicle_id': self.vehicle.id,
        })
        with self.assertRaises(UserError):
            batch.action_load_lpn(self.lpn.id)

    def test_load_lpn_requires_active_lpn(self):
        """Loading a shipped LPN should raise."""
        self.lpn.write({'lpn_state': 'shipped'})
        batch = self._make_batch()
        with self.assertRaises(UserError):
            batch.action_load_lpn(self.lpn.id)

    def test_load_non_lpn_raises(self):
        """Loading a plain stock.package (not LPN) should raise."""
        plain_package = self.env['stock.package'].create({'name': 'PLAIN-BOX'})
        batch = self._make_batch()
        with self.assertRaises(UserError):
            batch.action_load_lpn(plain_package.id)

    # ── Departure ─────────────────────────────────────────────────────────────

    def test_depart_sets_in_transit(self):
        """Departing sets LPN state to in_transit."""
        self.lpn.write({'lpn_state': 'active'})
        batch = self._make_batch()
        batch.action_load_lpn(self.lpn.id)
        batch.action_depart()
        self.assertEqual(self.lpn.lpn_state, 'in_transit')
        self.assertTrue(batch.departure_date)

    def test_depart_without_lpns_raises(self):
        """Departing an empty trip should raise."""
        batch = self._make_batch()
        with self.assertRaises(UserError):
            batch.action_depart()

    # ── POD Unloading ─────────────────────────────────────────────────────────

    def test_unload_lpn_ships_it(self):
        """Unloading an LPN should ship it and remove from batch."""
        self.lpn.write({'lpn_state': 'active'})
        batch = self._make_batch()
        batch.action_load_lpn(self.lpn.id)
        batch.action_depart()
        batch.action_unload_lpn(self.lpn.id, notes='Delivered OK')
        self.assertEqual(self.lpn.lpn_state, 'shipped')
        self.assertNotIn(self.lpn, batch.lpn_ids)

    def test_unload_last_lpn_closes_pod(self):
        """Unloading the last LPN on a trip should set pod_signed=True."""
        self.lpn.write({'lpn_state': 'active'})
        batch = self._make_batch()
        batch.action_load_lpn(self.lpn.id)
        batch.action_depart()
        batch.action_unload_lpn(self.lpn.id)
        self.assertTrue(batch.pod_signed)
        self.assertTrue(batch.pod_date)

    def test_unload_unknown_lpn_raises(self):
        """Unloading an LPN not on the trip should raise."""
        batch = self._make_batch()
        other_lpn = self.env['stock.package'].create({
            'is_lpn': True,
            'lpn_state': 'active',
        })
        with self.assertRaises(UserError):
            batch.action_unload_lpn(other_lpn.id)

    # ── LPN count / weight computed ───────────────────────────────────────────

    def test_lpn_count_computed(self):
        """lpn_count should reflect number of loaded LPNs."""
        self.lpn.write({'lpn_state': 'active'})
        batch = self._make_batch()
        self.assertEqual(batch.lpn_count, 0)
        batch.action_load_lpn(self.lpn.id)
        self.assertEqual(batch.lpn_count, 1)

    # ── Truck Location ────────────────────────────────────────────────────────

    def test_depart_creates_truck_location(self):
        """action_depart should create and link a transit location for the vehicle."""
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        # Clear any existing truck location
        self.vehicle.truck_location_id = False
        batch = self._make_batch()
        batch.action_load_lpn(lpn.id)
        batch.action_depart()
        self.assertTrue(batch.truck_location_id, 'Truck transit location should be set after depart')
        self.assertEqual(batch.truck_location_id.usage, 'transit')

    def test_depart_reuses_existing_truck_location(self):
        """action_depart reuses existing truck_location_id on vehicle."""
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        virtual_parent = self.env.ref('stock.stock_location_locations_virtual', raise_if_not_found=False)
        existing_loc = self.env['stock.location'].create({
            'name': 'Existing Truck Loc',
            'usage': 'transit',
            'location_id': virtual_parent.id if virtual_parent else self.warehouse.lot_stock_id.location_id.id,
        })
        self.vehicle.truck_location_id = existing_loc
        batch = self._make_batch()
        batch.action_load_lpn(lpn.id)
        batch.action_depart()
        self.assertEqual(batch.truck_location_id, existing_loc)

    def test_load_lpn_auto_creates_truck_location(self):
        """action_load_lpn sets truck_location_id on the batch."""
        self.vehicle.truck_location_id = False
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        batch = self._make_batch()
        batch.action_load_lpn(lpn.id)
        self.assertTrue(batch.truck_location_id)

    # ── Smart buttons on LPN ─────────────────────────────────────────────────

    def test_lpn_action_open_batch(self):
        """action_open_batch returns form action for the linked batch."""
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        batch = self._make_batch()
        batch.action_load_lpn(lpn.id)
        result = lpn.action_open_batch()
        self.assertEqual(result.get('res_model'), 'stock.picking.batch')
        self.assertEqual(result.get('res_id'), batch.id)

    def test_lpn_action_open_batch_no_batch_raises(self):
        """action_open_batch raises if LPN has no batch."""
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'draft'})
        from odoo.exceptions import UserError
        with self.assertRaises(UserError):
            lpn.action_open_batch()
