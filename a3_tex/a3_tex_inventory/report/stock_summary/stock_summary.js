// Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
frappe.query_reports["Stock Summary"] = {
	filters: [
		{ fieldname: "branch", label: __("Shop"), fieldtype: "Link", options: "Branch" },
		{
			fieldname: "item_group", label: __("Group"), fieldtype: "Link",
			options: "Item Group",
		},
	],
};
