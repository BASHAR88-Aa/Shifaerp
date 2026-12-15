"""Samples of finished lab tests stayed on "Samples To Collect": mark them collected."""

import frappe

from shifa.laboratory.samples import mark_collected_samples


def execute():
	mark_collected_samples()
