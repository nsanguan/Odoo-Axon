# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Tests for WHM fleet vehicle capacity extension."""
from odoo.tests import TransactionCase, tagged
from odoo.exceptions import UserError


@tagged('whm', 'whm_fleet')
class TestWhmFleetVehicle(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.brand = cls.env['fleet.vehicle.model.brand'].create({'name': 'WHM Test Brand'})
        cls.model = cls.env['fleet.vehicle.model'].create({
            'name': 'Test Truck',
            'brand_id': cls.brand.id,
        })
        cls.vehicle = cls.env['fleet.vehicle'].create({
            'model_id': cls.model.id,
            'license_plate': 'WHM-TEST-01',
            'max_load_weight': 1000.0,
            'max_load_volume': 5.0,
        })
        cls.warehouse = cls.env['stock.warehouse'].search([], limit=1)
        cls.lpn = cls.env['stock.package'].create({
            'name': 'WHM-FLEET-001',
            'is_lpn': True,
            'lpn_state': 'active',
            'tare_weight': 10.0,
            'volume': 0.5,
        })

    def test_vehicle_has_capacity_fields(self):
        """Vehicle should expose max_load_weight and max_load_volume."""
        self.assertEqual(self.vehicle.max_load_weight, 1000.0)
        self.assertEqual(self.vehicle.max_load_volume, 5.0)

    def test_vehicle_no_lpns_zero_load(self):
        """With no LPNs loaded, current load should be 0."""
        self.assertEqual(self.vehicle.current_load_weight, 0.0)
        self.assertEqual(self.vehicle.current_load_volume, 0.0)
        self.assertFalse(self.vehicle.is_overloaded)

    def test_vehicle_overload_weight(self):
        """check_capacity_for_lpn raises if LPN weight exceeds limit."""
        heavy_lpn = self.env['stock.package'].create({
            'name': 'WHM-HEAVY-001',
            'is_lpn': True,
            'lpn_state': 'active',
            'tare_weight': 1200.0,  # exceeds 1000 kg limit
            'volume': 0.1,
        })
        with self.assertRaises(UserError):
            self.vehicle.check_capacity_for_lpn(heavy_lpn)

    def test_vehicle_overload_volume(self):
        """check_capacity_for_lpn raises if LPN volume exceeds limit."""
        bulky_lpn = self.env['stock.package'].create({
            'name': 'WHM-BULKY-001',
            'is_lpn': True,
            'lpn_state': 'active',
            'tare_weight': 10.0,
            'volume': 6.0,  # exceeds 5.0 m³ limit
        })
        with self.assertRaises(UserError):
            self.vehicle.check_capacity_for_lpn(bulky_lpn)

    def test_vehicle_capacity_ok(self):
        """check_capacity_for_lpn does not raise for a small LPN."""
        self.vehicle.check_capacity_for_lpn(self.lpn)  # should not raise

    def test_vehicle_lpn_count_computed(self):
        """current_lpn_count equals number of on_truck LPNs assigned."""
        self.assertEqual(self.vehicle.current_lpn_count, 0)

    def test_vehicle_load_pct_unlimited(self):
        """With max_load_weight=0, load_weight_pct should be 0."""
        vehicle2 = self.env['fleet.vehicle'].create({
            'model_id': self.model.id,
            'license_plate': 'WHM-TEST-02',
            'max_load_weight': 0.0,
            'max_load_volume': 0.0,
        })
        self.assertEqual(vehicle2.load_weight_pct, 0.0)
        self.assertFalse(vehicle2.is_overloaded)

    def test_vehicle_no_overloaded_without_limits(self):
        """is_overloaded should be False when no limits defined."""
        vehicle3 = self.env['fleet.vehicle'].create({
            'model_id': self.model.id,
            'license_plate': 'WHM-TEST-03',
        })
        self.assertFalse(vehicle3.is_overloaded)

    def test_action_view_lpns_returns_act_window(self):
        """action_view_lpns returns an act_window over LPNs on this vehicle."""
        result = self.vehicle.action_view_lpns()
        self.assertEqual(result.get('type'), 'ir.actions.act_window')
        self.assertEqual(result.get('res_model'), 'stock.package')
        domain = result.get('domain', [])
        fleet_domain = [d for d in domain if isinstance(d, (list, tuple)) and d[0] == 'fleet_vehicle_id']
        self.assertTrue(fleet_domain, 'Domain should filter by fleet_vehicle_id')
        self.assertEqual(fleet_domain[0][2], self.vehicle.id)

    def test_action_view_lpns_empty_when_none_loaded(self):
        """action_view_lpns domain filters correctly; returns empty set when no LPNs loaded."""
        result = self.vehicle.action_view_lpns()
        domain = result.get('domain', [])
        records = self.env['stock.package'].search(domain)
        # vehicle has no LPNs assigned with lpn_state='on_truck' yet
        on_truck = records.filtered(lambda l: l.fleet_vehicle_id == self.vehicle and l.lpn_state == 'on_truck')
        self.assertEqual(len(on_truck), 0)
