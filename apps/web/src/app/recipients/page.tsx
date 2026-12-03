"use client";

import { ChangeEvent, FormEvent, useEffect, useState } from "react";
import DashboardShell from "@/components/dashboard-shell";
import DashboardHeader from "@/components/dashboard-header";
import {
  apiRequest,
  ApiError,
  Organization,
  ParticipantImportPreview,
  ParticipantImportResult,
  RecipientSummary,
  apiRequestText,
} from "@/lib/api";

const panel = "rounded-xl border border-[#e1e6dc] bg-[#fbfcf8] shadow-sm";
const button = "rounded-lg bg-[#173b30] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[#245541] disabled:cursor-not-allowed disabled:opacity-50";

export default function RecipientsPage() {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [organizationId, setOrganizationId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ParticipantImportPreview | null>(null);
  const [importResult, setImportResult] = useState<ParticipantImportResult | null>(null);
  const [recipients, setRecipients] = useState<RecipientSummary[]>([]);
  const [selectedRecipientId, setSelectedRecipientId] = useState("");
  const [recipientLoading, setRecipientLoading] = useState(false);
  const [certificateHtml, setCertificateHtml] = useState("");
  const [certificateBusy, setCertificateBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    async function loadOrganizations() {
      try {
        const rows = await apiRequest<Organization[]>("/api/v1/organizations");
        if (!active) return;
        setOrganizations(rows);
        if (rows.length > 0) setOrganizationId(rows[0].id);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Could not load organisations.");
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadOrganizations();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!organizationId) {
      setRecipients([]);
      setSelectedRecipientId("");
      setCertificateHtml("");
      return;
    }
    let active = true;
    setRecipientLoading(true);
    setCertificateHtml("");
    apiRequest<RecipientSummary[]>(
      `/api/v1/organizations/${organizationId}/recipients?limit=500`,
    )
      .then((rows) => {
        if (!active) return;
        setRecipients(rows);
        setSelectedRecipientId((current) =>
          rows.some((row) => row.id === current) ? current : rows[0]?.id ?? "",
        );
      })
      .catch((err) => {
        if (active) {
          setRecipients([]);
          setError(err instanceof Error ? err.message : "Could not load saved recipients.");
        }
      })
      .finally(() => {
        if (active) setRecipientLoading(false);
      });
    return () => { active = false; };
  }, [organizationId]);

  async function loadCertificatePreview() {
    if (!organizationId || !selectedRecipientId) return;
    setCertificateBusy(true);
    setCertificateHtml("");
    setError("");
    setNotice("");
    try {
      const html = await apiRequestText(
        `/api/v1/organizations/${organizationId}/recipients/${selectedRecipientId}/certificate-preview`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            certificate_title: "Certificate of Participation",
            signatory_label: "Authorised Representative",
            accent_color: "#222222",
          }),
        },
      );
      setCertificateHtml(html);
      setNotice("Server-generated certificate preview loaded. This is not an issued credential.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not generate the certificate preview.");
    } finally {
      setCertificateBusy(false);
    }
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const selected = event.target.files?.[0] ?? null;
    setFile(selected);
    setPreview(null);
    setImportResult(null);
    setError("");
    setNotice("");
  }

  async function createPreview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || !organizationId) return;
    setBusy(true);
    setError("");
    setNotice("");
    setPreview(null);
    setImportResult(null);
    try {
      const body = new FormData();
      body.append("file", file);
      const result = await apiRequest<ParticipantImportPreview>(
        `/api/v1/organizations/${organizationId}/participants/import-preview`,
        { method: "POST", body },
      );
      setPreview(result);
      setNotice("Preview generated. No recipients, credentials, PDFs or blockchain records were created.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not validate this CSV file.");
    } finally {
      setBusy(false);
    }
  }

  async function importParticipants() {
    if (!file || !organizationId || !preview || preview.eligible_count === 0) return;
    const confirmed = window.confirm(
      `Import ${preview.eligible_count} eligible T3 participants into ${selectedOrganization?.name ?? "this organisation"}? This creates recipient records only. It does not issue certificates.`,
    );
    if (!confirmed) return;

    setBusy(true);
    setError("");
    setNotice("");
    try {
      const body = new FormData();
      body.append("file", file);
      const result = await apiRequest<ParticipantImportResult>(
        `/api/v1/organizations/${organizationId}/participants/import`,
        { method: "POST", body },
      );
      setImportResult(result);
      setNotice(
        result.idempotent_replay
          ? "This exact CSV was already imported. No duplicate recipients were created."
          : "T3 recipient import completed. No certificates were issued.",
      );
      try {
        const savedRecipients = await apiRequest<RecipientSummary[]>(
          `/api/v1/organizations/${organizationId}/recipients?limit=500`,
        );
        setRecipients(savedRecipients);
        setSelectedRecipientId((current) =>
          savedRecipients.some((person) => person.id === current)
            ? current
            : savedRecipients[0]?.id ?? "",
        );
      } catch {
        setNotice("Import completed. Refresh the page if the recipient list does not update.");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not import these participants.");
    } finally {
      setBusy(false);
    }
  }

  const selectedOrganization = organizations.find((item) => item.id === organizationId);

  return (
    <DashboardShell>
      <DashboardHeader title="Recipients" />

      <main className="mt-8 space-y-6">
        <section className={`${panel} p-6 sm:p-8`}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-xs font-bold uppercase tracking-[.16em] text-[#397454]">SOLL Network · T3 cohort</p>
              <h1 className="mt-2 text-xl font-semibold tracking-tight text-[#20382c]">Review participant import</h1>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-[#718075]">
                Upload the original T3 registrations CSV to preview participants who are approved and marked as having joined the event.
              </p>
            </div>
            <span className="rounded-full border border-[#e1e6dc] bg-white px-3 py-1.5 text-xs font-semibold text-[#53675a]">
              Controlled import
            </span>
          </div>

          <form onSubmit={(event) => void createPreview(event)} className="mt-7 grid gap-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block text-sm font-medium text-[#304438]">
                Organisation
                <select
                  value={organizationId}
                  onChange={(event) => { setOrganizationId(event.target.value); setPreview(null); setImportResult(null); setCertificateHtml(""); }}
                  disabled={loading || organizations.length === 0}
                  className="mt-2 w-full rounded-lg border border-[#dce3d8] bg-white px-3 py-3 text-sm outline-none focus:border-[#668b6a] disabled:opacity-60"
                  required
                >
                  {organizations.map((item) => (
                    <option key={item.id} value={item.id}>{item.name}</option>
                  ))}
                </select>
                {selectedOrganization && (
                  <span className="mt-1.5 block text-xs text-[#879188]">
                    Your access: {selectedOrganization.role}
                  </span>
                )}
              </label>

              <label className="block text-sm font-medium text-[#304438]">
                T3 registrations CSV
                <input
                  type="file"
                  accept=".csv,text/csv"
                  onChange={handleFileChange}
                  className="mt-2 block w-full rounded-lg border border-[#dce3d8] bg-white px-3 py-2.5 text-sm text-[#53675a] file:mr-3 file:rounded-md file:border-0 file:bg-[#edf2e9] file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-[#315542]"
                  required
                />
                <span className="mt-1.5 block text-xs text-[#879188]">
                  CSV only · Maximum 1 MB · Maximum 5,000 rows
                </span>
              </label>
            </div>

            <div className="rounded-lg border border-[#e5e9e1] bg-white p-4">
              <p className="text-sm font-semibold text-[#304438]">Eligibility rules</p>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-xs leading-5 text-[#718075]">
                <li>approval_status must be Approved.</li>
                <li>has_joined_event must be Yes.</li>
                <li>Participant name and email must be valid.</li>
                <li>All rows with a duplicate eligible email are excluded from the preview.</li>
              </ul>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <button type="submit" disabled={busy || loading || !file || !organizationId} className={button}>
                {busy ? "Validating CSV…" : "Generate eligibility preview"}
              </button>
              {file && <span className="text-xs text-[#879188]">{file.name}</span>}
            </div>
          </form>

          {error && <p role="alert" className="mt-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
          {notice && <p role="status" className="mt-4 rounded-lg bg-[#edf4e8] p-3 text-sm text-[#315542]">{notice}</p>}
        </section>

        {preview && (
          <>
            <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              {[
                ["Eligible", preview.eligible_count],
                ["Not joined", preview.not_joined_count],
                ["Not approved", preview.not_approved_count],
                ["Invalid", preview.invalid_count],
                ["Duplicate", preview.duplicate_count],
              ].map(([label, value]) => (
                <div key={label} className={`${panel} p-4`}>
                  <p className="text-xs font-medium text-[#879188]">{label}</p>
                  <p className="mt-1 text-2xl font-semibold tabular-nums text-[#20382c]">{value}</p>
                </div>
              ))}
            </section>

            <section className={`${panel} overflow-hidden`}>
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#e8ece4] px-5 py-4">
                <div>
                  <h2 className="font-semibold text-[#20382c]">Eligible participants</h2>
                  <p className="mt-1 text-xs text-[#879188]">{preview.eligible_count} records passed the current rules · {preview.source_rows} source rows</p>
                </div>
                <span className="rounded-full bg-[#edf4e8] px-3 py-1 text-xs font-semibold text-[#315542]">Eligibility confirmed</span>
              </div>

              {preview.participants.length === 0 ? (
                <p className="p-6 text-sm text-[#879188]">No eligible participants were found. Review the validation issues below.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[680px] text-left text-sm">
                    <thead className="bg-[#f4f6f0] text-xs uppercase tracking-wide text-[#718075]">
                      <tr>
                        <th className="px-5 py-3 font-semibold">Source row</th>
                        <th className="px-5 py-3 font-semibold">Participant</th>
                        <th className="px-5 py-3 font-semibold">Email</th>
                        <th className="px-5 py-3 font-semibold">Course selected</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#edf0e9]">
                      {preview.participants.map((person) => (
                        <tr key={person.source_row}>
                          <td className="px-5 py-3 tabular-nums text-[#879188]">{person.source_row}</td>
                          <td className="px-5 py-3 font-medium text-[#304438]">{person.full_name}</td>
                          <td className="px-5 py-3 text-[#53675a]">{person.email}</td>
                          <td className="px-5 py-3 text-[#53675a]">{person.course_selected ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            {preview.issues.length > 0 && (
              <section className={`${panel} p-5`}>
                <h2 className="font-semibold text-[#20382c]">Validation issues</h2>
                <ul className="mt-3 max-h-56 space-y-2 overflow-y-auto text-xs text-[#8a5b32]">
                  {preview.issues.map((issue, index) => <li key={index}>{issue}</li>)}
                </ul>
              </section>
            )}

            <div className={`${panel} flex flex-wrap items-center justify-between gap-4 p-5`}>
              <div>
                <h2 className="font-semibold text-[#20382c]">Save eligible participants</h2>
                <p className="mt-1 max-w-2xl text-xs leading-5 text-[#718075]">
                  This creates recipient records and an import audit entry for the T3 programme. It does not create certificates, PDFs, emails or Stellar transactions.
                </p>
              </div>
              <button
                type="button"
                onClick={() => void importParticipants()}
                disabled={busy || preview.eligible_count === 0 || Boolean(importResult)}
                className={button}
              >
                {busy ? "Importing…" : importResult ? "Import recorded" : `Import ${preview.eligible_count} eligible participants`}
              </button>
            </div>

            {importResult && (
              <section className={`${panel} grid gap-3 p-5 sm:grid-cols-3`}>
                <div><p className="text-xs text-[#879188]">Created</p><p className="mt-1 text-2xl font-semibold text-[#20382c]">{importResult.created_count}</p></div>
                <div><p className="text-xs text-[#879188]">Already present</p><p className="mt-1 text-2xl font-semibold text-[#20382c]">{importResult.already_present_count}</p></div>
                <div><p className="text-xs text-[#879188]">Import batch</p><p className="mt-1 break-all font-mono text-xs text-[#53675a]">{importResult.batch_id}</p></div>
              </section>
            )}

            <section className={`${panel} space-y-4 p-5`}>
              <div>
                <h2 className="font-semibold text-[#20382c]">Certificate preview</h2>
                <p className="mt-1 text-xs leading-5 text-[#718075]">
                  Select an already-saved recipient. The preview is rendered by the API from that recipient and programme record.
                </p>
              </div>
              <div className="flex flex-col gap-3 sm:flex-row">
                <select
                  value={selectedRecipientId}
                  onChange={(event) => { setSelectedRecipientId(event.target.value); setCertificateHtml(""); }}
                  disabled={recipientLoading || recipients.length === 0}
                  className="min-w-0 flex-1 rounded-lg border border-[#dce3d8] bg-white px-3 py-3 text-sm text-[#304438] outline-none focus:border-[#668b6a] disabled:opacity-60"
                >
                  {recipients.length === 0 && <option value="">{recipientLoading ? "Loading recipients…" : "No saved recipients found"}</option>}
                  {recipients.map((person) => (
                    <option key={person.id} value={person.id}>
                      {person.full_name}{person.course_selected ? ` · ${person.course_selected}` : ""}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => void loadCertificatePreview()}
                  disabled={certificateBusy || recipientLoading || !selectedRecipientId}
                  className={button}
                >
                  {certificateBusy ? "Generating preview…" : "Generate certificate preview"}
                </button>
              </div>
              {recipients.length > 0 && (
                <p className="text-xs text-[#879188]">
                  {recipients.length} active recipient records loaded. Only saved records can be previewed.
                </p>
              )}
              {certificateHtml && (
                <div className="overflow-hidden rounded-xl border border-[#dce3d8] bg-white">
                  <div className="border-b border-[#e8ece4] bg-[#f4f6f0] px-4 py-2 text-xs font-semibold uppercase tracking-wide text-[#53675a]">
                    Server-rendered · Preview only · Not issued
                  </div>
                  <iframe
                    title="Certificate of Participation preview"
                    srcDoc={certificateHtml}
                    sandbox=""
                    referrerPolicy="no-referrer"
                    className="h-[760px] w-full bg-white"
                  />
                </div>
              )}
            </section>

            <p className="rounded-lg border border-[#e8ece4] bg-white p-4 text-xs leading-5 text-[#879188]">
              Import is a separate, explicit action. The backend recalculates eligibility from the uploaded file before saving and prevents duplicate organisation email records. Credentials are not issued by this workflow.
            </p>
          </>
        )}
      </main>
    </DashboardShell>
  );
}
