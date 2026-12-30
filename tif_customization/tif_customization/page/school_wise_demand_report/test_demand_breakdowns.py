from unittest import TestCase

import frappe

from .school_wise_demand_report import CATEGORIES, _category, _group_demand


class TestDemandBreakdowns(TestCase):
	def test_all_views_reconcile_and_show_zero_demand_parts(self):
		catalog = {}
		for code, title, category in (
			("MQHWB-01S1", "Sindhi Textbook-1", "Sindhi"),
			("MQHWB-02S1", "Sindhi Textbook-2", "Sindhi"),
			("MQKPUT6", "MQH KP Urdu Textbook Class 6", "KPK Edition"),
			("MQHTG-03U6", "MQH Teacher Guide", "Guide"),
			("NQ1", "Noorani Quaida", "Qaida"),
			("MQHWB-01/U/12", "Textbook 1", "MQH"),
		):
			item = frappe._dict(item_code=code, item_name=title, item_group="Books", disabled=0)
			item.category = _category(item)
			self.assertEqual(item.category, category)
			catalog[code] = item

		def line(code, province, order):
			return frappe._dict(
				item_code=code, school="School", school_name="School", school_status="Active",
				school_type="", customer=order, province=province, city="Same city", area="",
				sales_order=order, transaction_date="2026-12-01", qty=12, delivered_qty=5,
			)

		report = _group_demand([
			line("MQHWB-01S1", "Sindh", "SO-1"),
			line("MQKPUT6", "Sindh", "SO-1"),
			line("NQ1", "Punjab", "SO-2"),
		], catalog)
		for view in ("rows", "cities", "provinces", "parts"):
			self.assertEqual(sum(r["total_pending"] for r in report[view]), 21)
		self.assertEqual(len(report["cities"]), 2)
		self.assertEqual(len(report["parts"]), 6)
		self.assertEqual(report["summary"]["sales_orders"], 2)
		self.assertEqual(report["summary"]["sindhi_pending"], 7)
		self.assertEqual(sum(report["summary"][key] for key in CATEGORIES.values()), 21)
