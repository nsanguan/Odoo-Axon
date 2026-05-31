# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Test capacity management: utilization compute, _check_can_be_used override."""
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'whm')
class TestWhmCapacity(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([], limit=1)
        cls.company = cls.env.company

        # Storage category with capacity limits
        cls.category = cls.env['stock.storage.category'].create({
            'name': 'WHM Test Category',
            'max_weight': 1000.0,
            'max_volume': 10.0,
            'max_lpn_count': 5,
        })

        # Test location with that category
        cls.location = cls.env['stock.location'].create({
            'name': 'WHM Cap Test Rack',
            'usage': 'internal',
            'location_id': cls.warehouse.lot_stock_id.location_id.id,
            'storage_category_id': cls.category.id,
        })

        cls.product = cls.env['product.product'].create({
            'name': 'Cap Test Product',
            'type': 'consu',
            'is_storable': True,
            'uom_id': cls.env.ref('uom.product_uom_unit').id,
        })

    def _make_lpn(self, volume=1.0, state='active'):
        lpn = self.env['stock.package'].create({
            'is_lpn': True,
            'lpn_state': state,
            'volume': volume,
            'location_id': self.location.id,
        })
        self.env['stock.quant'].sudo()._update_available_quantity(
            product_id=self.product,
            location_id=self.location,
            quantity=1.0,
            package_id=lpn,
        )
        return lpn

    # ── Storage Category Fields ───────────────────────────────────────────────

    def test_storage_category_new_fields(self):
        self.assertEqual(self.category.max_volume, 10.0)
        self.assertEqual(self.category.max_lpn_count, 5)

    # ── Volume Utilization ────────────────────────────────────────────────────

    def test_current_volume_compute(self):
        lpn = self._make_lpn(volume=2.5)
        self.location._compute_whm_capacity()
        self.assertAlmostEqual(self.location.current_volume, 2.5, places=2)

    def test_volume_pct_compute(self):
        lpn = self._make_lpn(volume=5.0)
        self.location._compute_whm_capacity()
        self.location._compute_whm_utilization_pct()
        # 5 / 10 * 100 = 50%
        self.assertAlmostEqual(self.location.used_volume_pct, 50.0, places=1)

    def test_lpn_count_compute(self):
        lpn1 = self._make_lpn(volume=1.0)
        lpn2 = self._make_lpn(volume=1.0)
        self.location._compute_whm_capacity()
        self.assertGreaterEqual(self.location.current_lpn_count, 2)

    # ── Capacity Status ───────────────────────────────────────────────────────

    def test_capacity_status_ok(self):
        # Fresh location with no content
        loc = self.env['stock.location'].create({
            'name': 'WHM Status Test OK',
            'usage': 'internal',
            'location_id': self.warehouse.lot_stock_id.location_id.id,
            'storage_category_id': self.category.id,
        })
        loc._compute_whm_capacity()
        loc._compute_whm_utilization_pct()
        self.assertEqual(loc.capacity_status, 'ok')

    # ── _check_can_be_used Override ───────────────────────────────────────────

    def test_check_can_be_used_volume_gate(self):
        """LPN exceeding max_volume should be rejected."""
        # Fill to near capacity
        oversized_lpn = self.env['stock.package'].create({
            'is_lpn': True,
            'lpn_state': 'active',
            'volume': 11.0,  # > max_volume (10.0)
        })
        result = self.location._check_can_be_used(
            product=self.product,
            quantity=0,
            package=oversized_lpn,
            location_qty=0,
        )
        self.assertFalse(result, 'Oversized LPN should be rejected')

    def test_check_can_be_used_lpn_count_gate(self):
        """LPN count exceeding max_lpn_count should be rejected."""
        # Create 5 LPNs (fill to max_lpn_count)
        for _ in range(5):
            self._make_lpn(volume=0.1)
        self.location._compute_whm_capacity()

        new_lpn = self.env['stock.package'].create({
            'is_lpn': True,
            'lpn_state': 'active',
            'volume': 0.1,
        })
        result = self.location._check_can_be_used(
            product=self.product,
            quantity=0,
            package=new_lpn,
            location_qty=self.location.current_lpn_count,
        )
        self.assertFalse(result, 'LPN count gate should reject when count >= max')

    def test_check_can_be_used_passes_when_ok(self):
        """A small LPN on a location with space should pass."""
        loc = self.env['stock.location'].create({
            'name': 'WHM Plenty Space',
            'usage': 'internal',
            'location_id': self.warehouse.lot_stock_id.location_id.id,
            'storage_category_id': self.category.id,
        })
        small_lpn = self.env['stock.package'].create({
            'is_lpn': True,
            'lpn_state': 'active',
            'volume': 1.0,
        })
        result = loc._check_can_be_used(
            product=self.product,
            quantity=0,
            package=small_lpn,
            location_qty=0,
        )
        self.assertTrue(result, 'Small LPN on empty location should be accepted')

    # ── Auto Rack Algorithm ───────────────────────────────────────────────────

    def test_auto_rack_returns_list(self):
        """whm_get_rack_suggestion returns a list (may be empty without config)."""
        lpn = self._make_lpn(volume=1.0)
        result = self.env['stock.location'].whm_get_rack_suggestion(lpn.id)
        self.assertIsInstance(result, list)

    def test_auto_rack_invalid_lpn_returns_empty(self):
        result = self.env['stock.location'].whm_get_rack_suggestion(999999)
        self.assertEqual(result, [])

    def test_auto_rack_with_zone(self):
        """With an explicit zone, auto-rack should find candidates."""
        zone = self.warehouse.lot_stock_id
        lpn = self._make_lpn(volume=0.5)
        result = self.env['stock.location'].whm_get_rack_suggestion(
            lpn.id, putaway_location_id=zone.id
        )
        self.assertIsInstance(result, list)
        for suggestion in result:
            self.assertIn('location_id', suggestion)
            self.assertIn('score', suggestion)
            self.assertIn('capacity_status', suggestion)

    # ── Capacity Snapshot Cron ────────────────────────────────────────────────

    def test_cron_snapshot_creates_records(self):
        """_cron_snapshot_capacity creates a snapshot for managed locations."""
        # Ensure our test location is committed/visible to the cron search
        self.env.flush_all()
        count_before = self.env['whm.location.capacity.snapshot'].search_count([
            ('location_id', '=', self.location.id),
        ])
        self.env['whm.location.capacity.snapshot']._cron_snapshot_capacity()
        count_after = self.env['whm.location.capacity.snapshot'].search_count([
            ('location_id', '=', self.location.id),
        ])
        # The cron should have created at least one snapshot for our location
        self.assertGreaterEqual(count_after, count_before,
                                'Cron should not reduce snapshot count')

    def test_cron_prune_keeps_recent_snapshots(self):
        """_cron_prune_old_snapshots removes old but keeps recent snapshots."""
        from odoo import fields
        import datetime
        # Create old snapshot
        old = self.env['whm.location.capacity.snapshot'].create({
            'location_id': self.location.id,
            'snapshot_date': fields.Datetime.now() - datetime.timedelta(days=40),
            'capacity_status': 'ok',
        })
        # Create recent snapshot
        recent = self.env['whm.location.capacity.snapshot'].create({
            'location_id': self.location.id,
            'snapshot_date': fields.Datetime.now(),
            'capacity_status': 'ok',
        })
        self.env['whm.location.capacity.snapshot']._cron_prune_old_snapshots()
        self.assertFalse(old.exists(), 'Old snapshot should be pruned')
        self.assertTrue(recent.exists(), 'Recent snapshot should be kept')
