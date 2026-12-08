// The hospital works in Arabic: the setup wizard starts in Arabic whatever the browser's language.
// Anyone can still pick another language on its first slide.
if (frappe.setup?.utils) {
	frappe.setup.utils.get_browser_language = () => "ar";
}
