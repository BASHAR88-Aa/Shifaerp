from shifa.setup.inpatient import setup_inpatient
from shifa.setup.patient_fields import setup_patient_fields


def execute():
	setup_patient_fields()
	setup_inpatient()
