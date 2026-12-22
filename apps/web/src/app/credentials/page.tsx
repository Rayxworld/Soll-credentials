"use client";

import { useEffect, useMemo, useState } from "react";
import DashboardShell from "@/components/dashboard-shell";
import DashboardHeader from "@/components/dashboard-header";
import { apiRequest, apiRequestBlob, ApiError, Organization, RecipientSummary } from "@/lib/api";

type IssuedCredential = {
  recipient_id: string;
  status: string;
  credential_id: string;
  verification_url?: string;
};
type IssueResult = {
  issue_date: string;
  issued_count: number;
  already_issued_count: number;
  total_recipients: number;
  blockchain: "not_used";
  results: IssuedCredential[];
};
type CredentialRow = {
  credential_id: string;
  recipient_name: string;
  program: string | null;
  issued_at: string;
  certificate_issue_date?: string | null;
  revoked: boolean;
  download_url: string;
  verification_url: string;
};

function formatCertificateDate(value?: string | null, fallback?: string) {
  if (!value) return fallback ? new Date(fallback).toLocaleDateString() : "—";
  const [year, month, day] = value.split("-").map(Number);
  const suffix = day >= 11 && day <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[day % 10] ?? "th";
  return `${day}${suffix} ${new Date(Date.UTC(year, month - 1, 1)).toLocaleString("en-GB", { month: "long", timeZone: "UTC" })}, ${year}`;
}

const panel = "rounded-xl border border-[#e1e6dc] bg-white p-5 shadow-sm";
const action = "rounded-lg bg-[#173b30] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#245541] disabled:cursor-not-allowed disabled:opacity-50";

export default function CredentialsPage() {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [organizationId, setOrganizationId] = useState("");
  const [recipients, setRecipients] = useState<RecipientSummary[]>([]);
  const [programId, setProgramId] = useState("");
  const [issueDate, setIssueDate] = useState("2026-12-03");
  const [previewRecipientId, setPreviewRecipientId] = useState("");
  const [credentials, setCredentials] = useState<CredentialRow[]>([]);
  const [result, setResult] = useState<IssueResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [downloadingBatch, setDownloadingBatch] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    apiRequest<Organization[]>("/api/v1/organizations")
      .then((rows) => {
        if (!active) return;
        setOrganizations(rows);
        setOrganizationId(rows[0]?.id ?? "");
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load organisations.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!organizationId) {
      setRecipients([]);
      setCredentials([]);
      setProgramId("");
      return;
    }
    let active = true;
    Promise.all([
      apiRequest<RecipientSummary[]>(`/api/v1/organizations/${organizationId}/recipients?limit=500`),
      apiRequest<CredentialRow[]>(`/api/v1/organizations/${organizationId}/credentials?limit=500`),
    ]).then(([people, issued]) => {
      if (!active) return;
      setRecipients(people);
      setCredentials(issued);
      const programs = Array.from(new Map(people.filter((p) => p.program_id).map((p) => [p.program_id!, p.program_name ?? "Programme"])).entries());
      setProgramId((current) => programs.some(([id]) => id === current) ? current : programs[0]?.[0] ?? "");
    }).catch((err) => {
      if (active) setError(err instanceof Error ? err.message : "Could not load credentials.");
    });
    return () => { active = false; };
  }, [organizationId]);

  const programs = useMemo(() => Array.from(new Map(
    recipients.filter((person) => person.program_id)
      .map((person) => [person.program_id!, person.program_name ?? "Programme"]),
  ).entries()), [recipients]);
  const programmeRecipients = recipients.filter((person) => person.program_id === programId);
  const selectedOrganization = organizations.find((item) => item.id === organizationId);
  const activeCredentialCount = credentials.filter((credential) => !credential.revoked).length;
  const selectedPreviewRecipient = programmeRecipients.find((person) => person.id === previewRecipientId);

  useEffect(() => {
    if (!programmeRecipients.length) {
      setPreviewRecipientId("");
      return;
    }
    if (!programmeRecipients.some((person) => person.id === previewRecipientId)) {
      setPreviewRecipientId(programmeRecipients[0].id);
    }
  }, [programmeRecipients, previewRecipientId]);

  async function refreshCredentials() {
    if (!organizationId) return;
    const [people, issued] = await Promise.all([
      apiRequest<RecipientSummary[]>(`/api/v1/organizations/${organizationId}/recipients?limit=500`),
      apiRequest<CredentialRow[]>(`/api/v1/organizations/${organizationId}/credentials?limit=500`),
    ]);
    setRecipients(people);
    setCredentials(issued);
  }

  async function downloadAllCertificates() {
    if (!organizationId || credentials.length === 0 || downloadingBatch) return;
    setDownloadingBatch(true);
    setError("");
    setNotice("");
    try {
      const blob = await apiRequestBlob(
        `/api/v1/organizations/${organizationId}/credentials/batch-download`,
      );
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "SOLL-issued-certificates.zip";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
      setNotice("Your ZIP archive of active issued certificates is ready.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not download the certificate archive.");
    } finally {
      setDownloadingBatch(false);
    }
  }

  async function previewCertificatePdf() {
    if (!organizationId || !programId || !selectedPreviewRecipient || !issueDate) return;
    // Open the tab synchronously so the browser does not block the PDF after the request.
    const previewTab = window.open("", "_blank");
    if (!previewTab) {
      setError("Your browser blocked the preview tab. Allow pop-ups for this site and try again.");
      return;
    }
    previewTab.document.title = "SOLL Certificate PDF preview";
    previewTab.document.body.innerHTML = "<p style='font:14px sans-serif;padding:24px'>Generating non-issued PDF preview…</p>";
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const blob = await apiRequestBlob(
        `/api/v1/organizations/${organizationId}/programs/${programId}/recipients/${selectedPreviewRecipient.id}/preview-pdf?issue_date=${encodeURIComponent(issueDate)}`,
        { method: "POST" },
      );
      const url = URL.createObjectURL(blob);
      previewTab.location.href = url;
      setNotice(`Generated a PDF preview for ${selectedPreviewRecipient.full_name}. No credential was issued or saved.`);
    } catch (err) {
      previewTab.close();
      setError(err instanceof ApiError ? err.message : "Could not generate the PDF preview.");
    } finally {
      setBusy(false);
    }
  }

  async function issueNewT3Batch() {
    if (!organizationId || !programId || programmeRecipients.length === 0) return;
    const confirmed = window.confirm(
      `Create the new Training-the-trainer (T3) certificate batch for all ${programmeRecipients.length} active recipients? The displayed issue date will be 4th May, 2026. Existing certificates will remain unchanged.`,
    );
    if (!confirmed) return;
    setBusy(true);
    setError("");
    setNotice("");
    setResult(null);
    try {
      const response = await apiRequest<IssueResult>(
        `/api/v1/organizations/${organizationId}/programs/${programId}/issue-new-t3-batch?issue_date=2026-05-04`,
        { method: "POST" },
      );
      setResult(response);
      setNotice(`New T3 batch processed: ${response.issued_count} issued; ${response.already_issued_count} already existed in this new batch.`);
      await refreshCredentials();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "New T3 certificate batch failed.");
    } finally {
      setBusy(false);
    }
  }

  async function issueCertificates() {
    if (!organizationId || !programId || !issueDate || programmeRecipients.length === 0) return;
    const confirm = window.confirm(
      `Issue Certificate of Participation to ${programmeRecipients.length} recipients in ${programs.find(([id]) => id === programId)?.[1]}? The issue date will be ${issueDate}. This creates real platform records and PDFs; it does not use Stellar.`,
    );
    if (!confirm) return;
    setBusy(true);
    setError("");
    setNotice("");
    setResult(null);
    try {
      const response = await apiRequest<IssueResult>(
        `/api/v1/organizations/${organizationId}/programs/${programId}/issue?issue_date=${encodeURIComponent(issueDate)}`,
        { method: "POST" },
      );
      setResult(response);
      setNotice(`Issuance processed: ${response.issued_count} new certificates; ${response.already_issued_count} already existed.`);
      await refreshCredentials();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Certificate issuance failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <DashboardShell>
      <DashboardHeader title="Credentials" />
      <main className="mt-8 space-y-6">
        <section className={panel}>
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-[#eaf1e8] text-[#245541]" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" className="h-5 w-5" stroke="currentColor" strokeWidth="1.8">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 3v12m0 0 4-4m-4 4-4-4M5 17v3h14v-3" />
                </svg>
              </div>
              <div>
                <p className="text-xs font-bold uppercase tracking-[.16em] text-[#397454]">Bulk export</p>
                <h2 className="mt-1 text-lg font-semibold text-[#20382c]">Download certificate batch</h2>
                <p className="mt-1 max-w-xl text-sm leading-6 text-[#718075]">
                  Download every active certificate PDF for this organisation together in one ZIP file. No certificates are changed.
                </p>
                <p className="mt-2 text-xs font-medium text-[#53675a]">
                  {activeCredentialCount} active {activeCredentialCount === 1 ? "certificate" : "certificates"} available
                </p>
              </div>
            </div>
            <button
              type="button"
              className={`${action} min-h-11 whitespace-nowrap sm:min-w-[190px]`}
              onClick={() => void downloadAllCertificates()}
              disabled={!organizationId || activeCredentialCount === 0 || downloadingBatch}
            >
              {downloadingBatch ? "Preparing ZIP…" : "Download batch (.zip)"}
            </button>
          </div>
        </section>

        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-xs font-bold uppercase tracking-[.16em] text-[#397454]">SOLL Credential · Platform issuance</p>
              <h1 className="mt-2 text-xl font-semibold text-[#20382c]">Issue certificates of participation</h1>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-[#718075]">
                Generate individual PDF certificates, store them in the credential database and make each one independently verifiable.
                Stellar is not used for this issuance workflow.
              </p>
            </div>
            <span className="rounded-full border border-[#e1e6dc] bg-[#f5f7f1] px-3 py-1.5 text-xs font-semibold text-[#53675a]">Platform verified</span>
          </div>

          {error && <p role="alert" className="mt-5 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p>}
          {notice && <p role="status" className="mt-5 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">{notice}</p>}

          <div className="mt-6 grid gap-4 md:grid-cols-3">
            <label className="text-sm font-medium text-[#304438]">
              Organisation
              <select value={organizationId} onChange={(e) => { setOrganizationId(e.target.value); setResult(null); }} disabled={loading || !organizations.length} className="mt-2 w-full rounded-lg border border-[#dce3d8] bg-white px-3 py-3">
                {organizations.map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}
              </select>
              {selectedOrganization && <span className="mt-1 block text-xs text-[#879188]">Access: {selectedOrganization.role}</span>}
            </label>
            <label className="text-sm font-medium text-[#304438]">
              Programme
              <select value={programId} onChange={(e) => setProgramId(e.target.value)} disabled={!programs.length} className="mt-2 w-full rounded-lg border border-[#dce3d8] bg-white px-3 py-3">
                {programs.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              </select>
            </label>
            <label className="text-sm font-medium text-[#304438]">
              Issue date
              <input type="date" value={issueDate} onChange={(e) => setIssueDate(e.target.value)} className="mt-2 w-full rounded-lg border border-[#dce3d8] bg-white px-3 py-3" />
            </label>
          </div>

          <div className="mt-6 rounded-lg border border-[#e1e6dc] p-4">
            <div>
              <h2 className="text-sm font-semibold text-[#20382c]">Test one actual PDF (not issued)</h2>
              <p className="mt-1 text-xs leading-5 text-[#718075]">Generate the real PDF for one recipient to inspect the logo, course, issue date and layout. This does not create a credential, save a PDF, or issue a certificate.</p>
            </div>
            <div className="mt-3 flex flex-wrap items-end gap-3">
              <label className="min-w-[240px] flex-1 text-sm font-medium text-[#304438]">
                Test recipient
                <select value={previewRecipientId} onChange={(e) => setPreviewRecipientId(e.target.value)} disabled={!programmeRecipients.length || busy} className="mt-2 w-full rounded-lg border border-[#dce3d8] bg-white px-3 py-3">
                  {programmeRecipients.map((person) => <option key={person.id} value={person.id}>{person.full_name}{person.course_selected ? ` · ${person.course_selected}` : ""}</option>)}
                </select>
              </label>
              <button type="button" onClick={() => void previewCertificatePdf()} disabled={busy || !selectedPreviewRecipient || !issueDate} className="rounded-lg border border-[#b8c8b8] px-4 py-2.5 text-sm font-semibold text-[#245541] hover:bg-[#f5f7f1] disabled:cursor-not-allowed disabled:opacity-50">
                {busy ? "Generating…" : "Preview actual PDF"}
              </button>
            </div>
          </div>

          <div className="mt-6 flex flex-wrap items-center justify-between gap-4 rounded-lg bg-[#f5f7f1] p-4">
            <div>
              <p className="text-sm font-semibold text-[#20382c]">{programmeRecipients.length} active recipients in this programme</p>
              <p className="mt-1 text-xs text-[#718075]">Existing certificates will be skipped to prevent duplicate issuance.</p>
            </div>
            <button type="button" onClick={() => void issueNewT3Batch()} disabled={busy || !programId || !programmeRecipients.length || !selectedOrganization || !["owner","admin","issuer"].includes(selectedOrganization.role)} className={action}>
              {busy ? "Issuing…" : "Issue new T3 batch"}
            </button>
            <button type="button" onClick={() => void issueCertificates()} disabled={busy || !programId || !programmeRecipients.length || !selectedOrganization || !["owner","admin","issuer"].includes(selectedOrganization.role)} className={action}>
              {busy ? "Issuing…" : "Issue certificates"}
            </button>
          </div>
          {result && (
            <div className="mt-5 rounded-lg border border-[#e1e6dc] p-4">
              <h2 className="font-semibold text-[#20382c]">Issuance result</h2>
              <p className="mt-2 text-sm text-[#53675a]">{result.issued_count} issued · {result.already_issued_count} already issued · {result.total_recipients} total</p>
              <p className="mt-1 text-xs text-[#879188]">Issue date: {result.issue_date} · Blockchain: not used</p>
              <ul className="mt-3 max-h-56 space-y-2 overflow-auto text-sm">
                {result.results.map((row) => (
                  <li key={row.recipient_id} className="flex flex-wrap items-center justify-between gap-2 border-t border-[#edf0e9] pt-2">
                    <span className="text-[#304438]">{recipients.find((p) => p.id === row.recipient_id)?.full_name ?? row.recipient_id}</span>
                    <span className="text-xs text-[#718075]">{row.status}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>

        <section className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold text-[#20382c]">Issued certificates</h2>
              <p className="mt-1 text-sm text-[#718075]">Download PDFs or open the public verification record.</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="rounded-lg border border-[#dce3d8] px-3 py-2 text-sm font-medium text-[#304438]" onClick={() => void refreshCredentials()} disabled={!organizationId}>Refresh</button>
            </div>
          </div>
          {credentials.length === 0 ? (
            <div className="grid min-h-40 place-items-center text-center">
              <p className="text-sm text-[#879188]">No certificates have been issued for this organisation yet.</p>
            </div>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[620px] text-left text-sm">
                <thead className="border-b border-[#e7ebe3] text-xs uppercase tracking-wide text-[#879188]">
                  <tr><th className="py-3 pr-3">Recipient</th><th className="py-3 pr-3">Programme</th><th className="py-3 pr-3">Issue date</th><th className="py-3">Actions</th></tr>
                </thead>
                <tbody>
                  {credentials.map((credential) => (
                    <tr key={credential.credential_id} className="border-b border-[#edf0e9]">
                      <td className="py-3 pr-3 font-medium text-[#304438]">{credential.recipient_name}</td>
                      <td className="py-3 pr-3 text-[#718075]">{credential.program ?? "—"}</td>
                      <td className="py-3 pr-3 text-[#718075]">{formatCertificateDate(credential.certificate_issue_date, credential.issued_at)}</td>
                      <td className="py-3">
                        <div className="flex flex-wrap gap-3">
                          <a className="font-semibold text-[#397454] underline" href={`/api/v1/public/credentials/${credential.credential_id}/pdf`} target="_blank" rel="noreferrer">PDF</a>
                          <a className="font-semibold text-[#397454] underline" href={`/verify?credential_id=${credential.credential_id}`} target="_blank" rel="noreferrer">Verify</a>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>
    </DashboardShell>
  );
}
