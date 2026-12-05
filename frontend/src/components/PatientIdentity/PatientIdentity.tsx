'use client';

import { useEffect, useState } from "react";
import { getPatientLabel, savePatientLabel, PATIENT_LABEL_PATTERN } from "@/lib/patient";

export function PatientIdentity({ sessionId }: { sessionId: string }) {
  const [value, setValue] = useState("");
  useEffect(() => { setValue(getPatientLabel(sessionId)); }, [sessionId]);
  const valid = !value || PATIENT_LABEL_PATTERN.test(value);
  return (
    <section className="rounded-xl border border-gray-200 bg-white p-5 space-y-2" aria-labelledby="patient-label-heading">
      <h2 id="patient-label-heading" className="font-semibold">1. Enter the patient ID</h2>
      <label className="block text-sm font-medium" htmlFor="patient-label">PATIENT ID</label>
      <input id="patient-label" value={value} maxLength={45} placeholder="MIKE-01"
        onChange={(e) => { const next = e.target.value.toUpperCase().trim(); setValue(next); savePatientLabel(sessionId, next); }}
        aria-describedby="patient-label-help patient-label-error" aria-invalid={!valid}
        className="w-full rounded-lg border border-gray-300 px-3 py-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500" />
      <p id="patient-label-help" className="text-sm text-gray-600">
        Use a fictional name and number, such as MIKE-01. Do not use a real person&apos;s name or patient identifier. Use the same ID for follow-up visits.
      </p>
      <p id="patient-label-error" role={!valid ? "alert" : undefined} className="text-sm text-red-700">
        {!valid && "Enter a fictional name, a hyphen, and a number, for example MIKE-01."}
      </p>
      <p className="text-xs text-gray-500">Patient ID links the history. A separate session ID identifies each visit.</p>
    </section>
  );
}
