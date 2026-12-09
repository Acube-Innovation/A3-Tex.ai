// Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
frappe.query_reports["Item Wise Purchase And Sales"] = {
	filters: [
		{
			fieldname: "from_date", label: __("From"), fieldtype: "Date",
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -1),
		},
		{
			fieldname: "to_date", label: __("To"), fieldtype: "Date",
			default: frappe.datetime.get_today(),
		},
		{ fieldname: "branch", label: __("Shop"), fieldtype: "Link", options: "Branch" },
	],
};
