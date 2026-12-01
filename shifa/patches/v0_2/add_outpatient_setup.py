from shifa.setup.outpatient import setup_outpatient
from shifa.setup.patient_fields import setup_patient_fields


def execute():
	setup_patient_fields()
	setup_outpatient()
