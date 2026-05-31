# Part of WHM. See LICENSE file for full copyright and licensing details.
"""WHM JSON-RPC API — lightweight endpoints for mobile WMS integration.

All endpoints require a valid session cookie (standard Odoo auth).
Responses follow the Odoo JSON-RPC 2.0 envelope, returning a `result` dict.
"""
import logging
from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class WhmApiController(http.Controller):

    # ── LPN Lookup ─────────────────────────────────────────────────────────

    @http.route('/whm/api/lpn/scan', type='json', auth='user', methods=['POST'])
    def lpn_scan(self, barcode):
        """Resolve a barcode to an LPN and return status + rack suggestions.

        Args:
            barcode (str): Scanned barcode (LPN name or origin_ref).

        Returns:
            dict: {found, lpn, suggestions, scan_log_id}
        """
        env = request.env
        lpns = env['stock.package'].search([
            ('is_lpn', '=', True),
            '|',
            ('name', '=', barcode),
            ('origin_ref', '=', barcode),
        ], limit=1)

        if not lpns:
            log = env['whm.scan.log'].log_scan(barcode, result='not_found')
            return {'found': False, 'lpn': None, 'suggestions': [], 'scan_log_id': log.id}

        lpn = lpns[0]
        suggestions = []
        result_code = 'lpn_found'
        location_id = None

        if lpn.lpn_state == 'on_truck':
            result_code = 'pod_dispatched'
        elif lpn.lpn_state == 'active':
            raw = lpn.location_id.whm_get_rack_suggestion(lpn.id) if lpn.location_id else []
            suggestions = raw
            if raw:
                result_code = 'rack_suggested'
                location_id = raw[0].get('location_id')

        log = env['whm.scan.log'].log_scan(
            barcode,
            lpn_id=lpn.id,
            result=result_code,
            location_id=location_id,
        )

        return {
            'found': True,
            'lpn': {
                'id': lpn.id,
                'name': lpn.name,
                'state': lpn.lpn_state,
                'gross_weight': lpn.gross_weight,
                'volume': lpn.volume,
                'location': lpn.location_id.complete_name if lpn.location_id else None,
                'batch_id': lpn.batch_id.id if lpn.batch_id else None,
                'days_in_state': lpn.days_in_state,
                'is_stale': lpn.is_stale,
            },
            'suggestions': suggestions,
            'scan_log_id': log.id,
        }

    # ── LPN State Change ───────────────────────────────────────────────────

    @http.route('/whm/api/lpn/activate', type='json', auth='user', methods=['POST'])
    def lpn_activate(self, lpn_id):
        """Activate a draft LPN."""
        lpn = request.env['stock.package'].browse(lpn_id)
        if not lpn.exists() or not lpn.is_lpn:
            return {'success': False, 'error': 'LPN not found'}
        lpn.action_activate()
        return {'success': True, 'state': lpn.lpn_state}

    # ── Capacity Dashboard ─────────────────────────────────────────────────

    @http.route('/whm/api/capacity/summary', type='json', auth='user', methods=['POST'])
    def capacity_summary(self, warehouse_id=None):
        """Return capacity summary for all managed locations.

        Args:
            warehouse_id (int|None): Optionally filter by warehouse.

        Returns:
            dict: {locations: [...], stats: {ok, warning, critical}}
        """
        domain = [
            ('usage', '=', 'internal'),
            ('storage_category_id', '!=', False),
            ('active', '=', True),
        ]
        if warehouse_id:
            domain.append(('warehouse_id', '=', warehouse_id))

        locs = request.env['stock.location'].search(domain, limit=200)
        result = []
        stats = {'ok': 0, 'warning': 0, 'critical': 0}
        for loc in locs:
            status = loc.capacity_status or 'ok'
            stats[status] = stats.get(status, 0) + 1
            result.append({
                'id': loc.id,
                'name': loc.complete_name,
                'weight_pct': loc.used_weight_pct,
                'volume_pct': loc.used_volume_pct,
                'lpn_pct': loc.used_lpn_pct,
                'lpn_count': loc.current_lpn_count,
                'status': status,
            })

        return {'locations': result, 'stats': stats}

    # ── Cycle Count ────────────────────────────────────────────────────────

    @http.route('/whm/api/cycle_count/list', type='json', auth='user', methods=['POST'])
    def cycle_count_list(self, state=None):
        """Return cycle counts, optionally filtered by state."""
        domain = []
        if state:
            domain.append(('state', '=', state))
        counts = request.env['whm.cycle.count'].search(domain, limit=50)
        return {
            'counts': [
                {
                    'id': cc.id,
                    'name': cc.name,
                    'location': cc.location_id.complete_name,
                    'state': cc.state,
                    'scheduled_date': cc.scheduled_date.isoformat() if cc.scheduled_date else None,
                    'line_count': len(cc.line_ids),
                }
                for cc in counts
            ]
        }
