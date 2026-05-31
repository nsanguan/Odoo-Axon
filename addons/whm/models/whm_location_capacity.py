# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Extend stock.location with:
- Real-time volume & LPN count utilization tracking
- Utilisation percentage fields and capacity status
- Override _check_can_be_used() to gate CBM and LPN count
- Auto-Racking algorithm: whm_get_rack_suggestion()
"""
from odoo import api, fields, models


class WhmLocationCapacity(models.Model):
    _inherit = 'stock.location'

    # ── Volume Utilization ────────────────────────────────────────────────────

    current_volume = fields.Float(
        'Current Volume (m³)',
        compute='_compute_whm_capacity',
        store=True,
        digits=(10, 4),
    )
    forecast_volume = fields.Float(
        'Forecast Volume (m³)',
        compute='_compute_whm_capacity',
        store=True,
        digits=(10, 4),
    )

    # ── LPN Count ────────────────────────────────────────────────────────────

    current_lpn_count = fields.Integer(
        'Current LPN Count',
        compute='_compute_whm_capacity',
        store=True,
    )

    # ── Utilisation Percentages ───────────────────────────────────────────────

    used_weight_pct = fields.Float(
        'Weight Used (%)',
        compute='_compute_whm_utilization_pct',
        store=True,
        digits=(5, 1),
    )
    used_volume_pct = fields.Float(
        'Volume Used (%)',
        compute='_compute_whm_utilization_pct',
        store=True,
        digits=(5, 1),
    )
    used_lpn_pct = fields.Float(
        'LPN Slots Used (%)',
        compute='_compute_whm_utilization_pct',
        store=True,
        digits=(5, 1),
    )
    capacity_status = fields.Selection(
        selection=[
            ('ok', 'OK'),
            ('warning', 'Warning'),
            ('critical', 'Critical'),
        ],
        string='Capacity Status',
        compute='_compute_whm_utilization_pct',
        store=True,
    )

    # ────────────────────────────────────────────────────────────────────────
    # Compute — Volume & LPN count
    # ────────────────────────────────────────────────────────────────────────

    @api.depends(
        'quant_ids.package_id.volume',
        'quant_ids.package_id.is_lpn',
        'incoming_move_line_ids.result_package_id.volume',
        'outgoing_move_line_ids.package_id.volume',
    )
    def _compute_whm_capacity(self):
        """Compute current/forecast LPN volume and LPN count for each location.

        Mirrors the net_weight / forecast_weight compute pattern in stock.location
        (addons/stock/models/stock_location.py).
        """
        for location in self:
            lpn_quants = location.quant_ids.filtered(
                lambda q: q.package_id and q.package_id.is_lpn and q.quantity > 0
            )
            seen_lpn_ids = set()
            vol = 0.0
            for quant in lpn_quants:
                if quant.package_id.id not in seen_lpn_ids:
                    seen_lpn_ids.add(quant.package_id.id)
                    vol += quant.package_id.volume or 0.0

            incoming_vol = sum(
                ml.result_package_id.volume or 0.0
                for ml in location.incoming_move_line_ids
                if ml.result_package_id
                and ml.result_package_id.is_lpn
                and ml.result_package_id.id not in seen_lpn_ids
                and ml.state not in ('done', 'cancel')
            )
            outgoing_vol = sum(
                ml.package_id.volume or 0.0
                for ml in location.outgoing_move_line_ids
                if ml.package_id
                and ml.package_id.is_lpn
                and ml.state not in ('done', 'cancel')
            )

            location.current_volume = vol
            location.forecast_volume = max(0.0, vol + incoming_vol - outgoing_vol)
            location.current_lpn_count = len(seen_lpn_ids)

    @api.depends(
        'forecast_weight',
        'forecast_volume',
        'current_lpn_count',
        'storage_category_id.max_weight',
        'storage_category_id.max_volume',
        'storage_category_id.max_lpn_count',
    )
    def _compute_whm_utilization_pct(self):
        for location in self:
            cat = location.storage_category_id

            weight_pct = 0.0
            if cat and cat.max_weight:
                weight_pct = min(100.0, location.forecast_weight / cat.max_weight * 100)

            volume_pct = 0.0
            if cat and cat.max_volume:
                volume_pct = min(100.0, location.forecast_volume / cat.max_volume * 100)

            lpn_pct = 0.0
            if cat and cat.max_lpn_count:
                lpn_pct = min(100.0, location.current_lpn_count / cat.max_lpn_count * 100)

            location.used_weight_pct = weight_pct
            location.used_volume_pct = volume_pct
            location.used_lpn_pct = lpn_pct

            max_pct = max(weight_pct, volume_pct, lpn_pct)
            if max_pct >= 90.0:
                location.capacity_status = 'critical'
            elif max_pct >= 70.0:
                location.capacity_status = 'warning'
            else:
                location.capacity_status = 'ok'

    # ────────────────────────────────────────────────────────────────────────
    # Override _check_can_be_used — add CBM + LPN count gates
    # ────────────────────────────────────────────────────────────────────────

    def _check_can_be_used(self, product, quantity=0, package=None, location_qty=0):
        """Extend Odoo's capacity check with WHM volume and LPN count gates.

        Source reference:
          addons/stock/models/stock_location.py L418 — original _check_can_be_used()
          addons/stock/models/product_strategy.py   — _get_putaway_location() caller

        Calls super() first to preserve all existing weight / product / package
        quantity checks, then adds WHM-specific CBM and LPN count validation.
        """
        if not super()._check_can_be_used(product, quantity, package, location_qty):
            return False

        cat = self.storage_category_id
        if not cat:
            return True

        # Volume check
        if cat.max_volume:
            lpn_volume = (
                package.volume
                if package and getattr(package, 'is_lpn', False)
                else 0.0
            )
            if self.forecast_volume + lpn_volume > cat.max_volume:
                return False

        # LPN count check
        if cat.max_lpn_count:
            is_lpn = package and getattr(package, 'is_lpn', False)
            if is_lpn and self.current_lpn_count >= cat.max_lpn_count:
                return False

        return True

    # ────────────────────────────────────────────────────────────────────────
    # Auto-Racking Algorithm
    # ────────────────────────────────────────────────────────────────────────

    @api.model
    def whm_get_rack_suggestion(self, lpn_id, putaway_location_id=None):
        """Return the top-3 optimal rack locations for an LPN.

        Designed for direct OWL RPC call:
          env.services.orm.call("stock.location", "whm_get_rack_suggestion", [[], lpn_id])

        Algorithm (5 stages):
          1. Candidate pool  — internal child locations of putaway zone, not critical
          2. Hard filter     — _check_can_be_used() must pass
          3. Putaway pre-filter — flag locations targeted by matching putaway rules
          4. Multi-factor score:
               S = 0.35*(1-weight_pct) + 0.35*(1-volume_pct) + 0.20*(1-lpn_pct)
                   + consolidation_bonus(0.3) + rule_bonus(0.5) - fill_penalty(0.1)
          5. Return top 3 as JSON-serializable list of dicts.

        :param lpn_id: ID of the LPN (stock.package with is_lpn=True)
        :param putaway_location_id: Optional zone root override.
        :returns: list[dict] with location detail and capacity metrics.
        """
        lpn = self.env['stock.package'].browse(lpn_id)
        if not lpn.exists() or not lpn.is_lpn:
            return []

        # Resolve putaway zone
        if putaway_location_id:
            zone = self.browse(putaway_location_id)
        else:
            config = self.env['whm.auto.rack.config'].search(
                [('company_id', '=', self.env.company.id), ('active', '=', True)],
                limit=1,
            )
            zone = config.putaway_zone_id if config else self.env.ref(
                'stock.stock_location_stock', raise_if_not_found=False
            )
        if not zone:
            return []

        # Stage 1: Candidate pool
        candidates = self.search([
            ('id', 'child_of', zone.id),
            ('usage', '=', 'internal'),
            ('active', '=', True),
            ('capacity_status', '!=', 'critical'),
        ])

        # Stage 2: Hard filter
        lpn_products = lpn.contained_quant_ids.mapped('product_id')
        valid_candidates = candidates.filtered(
            lambda loc: loc._check_can_be_used(
                product=lpn_products[:1] if lpn_products else self.env['product.product'],
                quantity=0,
                package=lpn,
                location_qty=loc.current_lpn_count,
            )
        )
        if not valid_candidates:
            return []

        # Stage 3: Putaway rule pre-filter
        putaway_preferred_ids = set()
        for product in lpn_products:
            putaway_loc = zone._get_putaway_strategy(product, quantity=0, package=lpn)
            if putaway_loc and putaway_loc != zone:
                putaway_preferred_ids.add(putaway_loc.id)

        # Stage 4: Score each candidate
        scored = []
        for loc in valid_candidates:
            cat = loc.storage_category_id
            weight_avail = 1.0 - (loc.used_weight_pct / 100.0) if cat and cat.max_weight else 1.0
            volume_avail = 1.0 - (loc.used_volume_pct / 100.0) if cat and cat.max_volume else 1.0
            lpn_avail = 1.0 - (loc.used_lpn_pct / 100.0) if cat and cat.max_lpn_count else 1.0

            existing_categ = loc.quant_ids.mapped('product_id.categ_id')
            lpn_categ = lpn_products.mapped('categ_id')
            consolidation_bonus = 0.3 if (existing_categ & lpn_categ and not loc.is_empty) else 0.0
            rule_bonus = 0.5 if loc.id in putaway_preferred_ids else 0.0
            fill_penalty = 0.1 if (not loc.is_empty and loc.id not in putaway_preferred_ids) else 0.0

            score = (
                0.35 * weight_avail
                + 0.35 * volume_avail
                + 0.20 * lpn_avail
                + consolidation_bonus
                + rule_bonus
                - fill_penalty
            )
            scored.append((score, loc))

        scored.sort(key=lambda t: t[0], reverse=True)

        result = []
        for score, loc in scored[:3]:
            cat = loc.storage_category_id
            result.append({
                'location_id': loc.id,
                'name': loc.name,
                'complete_name': loc.complete_name,
                'score': round(score * 100, 1),
                'weight_pct': round(loc.used_weight_pct, 1),
                'volume_pct': round(loc.used_volume_pct, 1),
                'lpn_pct': round(loc.used_lpn_pct, 1),
                'capacity_status': loc.capacity_status or 'ok',
                'available_weight_kg': (
                    round(cat.max_weight - loc.forecast_weight, 2)
                    if cat and cat.max_weight else None
                ),
                'available_volume_cbm': (
                    round(cat.max_volume - loc.forecast_volume, 4)
                    if cat and cat.max_volume else None
                ),
                'available_lpn_slots': (
                    cat.max_lpn_count - loc.current_lpn_count
                    if cat and cat.max_lpn_count else None
                ),
            })
        return result

    def action_whm_view_lpns(self):
        """Open list of LPNs currently at this location."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'LPNs at {self.name}',
            'res_model': 'stock.package',
            'view_mode': 'list,form',
            'domain': [('is_lpn', '=', True), ('location_id', '=', self.id)],
            'context': {'default_is_lpn': True},
        }

    def action_create_putaway_rule_for_lpn(self, lpn_id):
        """Create a putaway rule pointing to this location for the LPN's products.

        Called after the operator confirms a rack suggestion in the UI.
        If a rule already exists for the same product+location, updates it.

        :param lpn_id: ID of the LPN (stock.package).
        :returns: dict with created rule IDs.
        """
        self.ensure_one()
        lpn = self.env['stock.package'].browse(lpn_id)
        if not lpn.exists() or not lpn.is_lpn:
            return {'rule_ids': []}

        products = lpn.contained_quant_ids.mapped('product_id')
        if not products:
            return {'rule_ids': []}

        rule_ids = []
        for product in products:
            existing = self.env['stock.putaway.rule'].search([
                ('product_id', '=', product.id),
                ('location_out_id', '=', self.id),
            ], limit=1)
            if existing:
                rule_ids.append(existing.id)
            else:
                # Use the warehouse's stock location as the input location
                wh = self.env['stock.warehouse'].search([
                    ('lot_stock_id', 'child_of', self.id),
                    ('company_id', '=', self.company_id.id or self.env.company.id),
                ], limit=1)
                location_in = wh.lot_stock_id if wh else self.env['stock.location'].search([
                    ('usage', '=', 'internal'),
                    ('active', '=', True),
                    ('company_id', '=', self.company_id.id or self.env.company.id),
                ], limit=1)
                rule = self.env['stock.putaway.rule'].create({
                    'product_id': product.id,
                    'location_in_id': location_in.id,
                    'location_out_id': self.id,
                })
                rule_ids.append(rule.id)
        return {'rule_ids': rule_ids}
