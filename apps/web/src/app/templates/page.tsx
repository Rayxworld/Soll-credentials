"use client";

import DashboardShell from "@/components/dashboard-shell";
import DashboardHeader from "@/components/dashboard-header";

const frame = "border border-[#171717]";

export default function TemplateStudioPage() {
  return (
    <DashboardShell>
      <div className="print:hidden">
        <DashboardHeader title="Certificate templates" />
      </div>

      <main className="mx-auto max-w-6xl space-y-5">
        <section className="flex flex-wrap items-start justify-between gap-4 print:hidden">
          <div>
            <p className="text-sm font-semibold uppercase tracking-[0.18em] text-neutral-500">SOLL Credential · T3</p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-neutral-950">Certificate of Participation</h1>
            <p className="mt-1 max-w-2xl text-sm text-neutral-600">
              Approved monochrome direction for SOLL Network. This is a design preview, not an issued credential.
            </p>
          </div>
          <button
            type="button"
            onClick={() => window.print()}
            className="rounded-lg bg-neutral-950 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-neutral-800"
          >
            Print preview
          </button>
        </section>

        <section className="rounded-2xl border border-neutral-200 bg-neutral-100 p-3 sm:p-6 print:border-0 print:bg-white print:p-0">
          <article
            aria-label="SOLL Network T3 Certificate of Participation preview"
            className={`relative mx-auto flex aspect-[1.414/1] w-full max-w-[1100px] flex-col items-center justify-center overflow-hidden bg-white px-[7%] py-[5%] text-center text-neutral-950 shadow-xl print:shadow-none ${frame}`}
          >
            <div className="pointer-events-none absolute inset-[10px] border border-neutral-300 sm:inset-[14px]" />
            <div className="relative flex flex-col items-center">
              <div className="text-[clamp(12px,2vw,20px)] font-black uppercase tracking-[0.22em]">
                SOLL NETWORK
              </div>
              <div className="mt-[1.6%] h-px w-24 bg-neutral-900" />
              <p className="mt-[3%] text-[clamp(9px,1.4vw,15px)] font-medium uppercase tracking-[0.32em] text-neutral-600">
                T3
              </p>
              <h2 className="mt-[1.4%] font-serif text-[clamp(22px,4.2vw,48px)] leading-none tracking-wide">
                Certificate
              </h2>
              <p className="mt-[1.2%] text-[clamp(9px,1.5vw,16px)] font-medium uppercase tracking-[0.24em] text-neutral-600">
                of Participation
              </p>
              <p className="mt-[4%] text-[clamp(8px,1.25vw,14px)] text-neutral-600">
                This certificate is presented to
              </p>
              <p className="mt-[1.2%] max-w-full break-words font-serif text-[clamp(18px,3.6vw,40px)] leading-tight">
                [PARTICIPANT FULL NAME]
              </p>
              <div className="mt-[1.2%] h-px w-[58%] bg-neutral-300" />
              <p className="mt-[2.5%] max-w-[78%] text-[clamp(8px,1.25vw,14px)] leading-relaxed text-neutral-700">
                in recognition of their participation in the T3 programme, presented by
              </p>
              <p className="mt-[1%] text-[clamp(11px,1.8vw,19px)] font-bold tracking-wide">
                SOLL NETWORK
              </p>
            </div>

            <div className="relative mt-auto flex w-full items-end justify-between gap-5 px-[2%] pt-[4%] text-left">
              <div className="w-[34%] border-t border-neutral-500 pt-2">
                <p className="text-[clamp(7px,1vw,11px)] font-semibold uppercase tracking-wide">SOLL Network</p>
                <p className="mt-0.5 text-[clamp(6px,0.85vw,9px)] text-neutral-500">Authorised Signatory</p>
              </div>
              <div className="text-center">
                <p className="text-[clamp(6px,0.85vw,9px)] text-neutral-500">Credential ID</p>
                <p className="mt-0.5 font-mono text-[clamp(6px,0.9vw,10px)] text-neutral-700">[GENERATED ON ISSUE]</p>
              </div>
              <div className="w-[34%] border-t border-neutral-500 pt-2 text-right">
                <p className="text-[clamp(7px,1vw,11px)] font-semibold">[ISSUE DATE]</p>
                <p className="mt-0.5 text-[clamp(6px,0.85vw,9px)] text-neutral-500">Date of Issue</p>
              </div>
            </div>
            <p className="relative mt-[2%] text-[clamp(5px,0.75vw,8px)] uppercase tracking-[0.18em] text-neutral-400">
              Verification details are added when the credential is issued
            </p>
          </article>
        </section>

        <section className="grid gap-3 text-sm sm:grid-cols-3 print:hidden">
          <div className="rounded-xl border border-neutral-200 bg-white p-4">
            <p className="font-semibold text-neutral-900">Recognition</p>
            <p className="mt-1 text-neutral-600">Participation only. No claim of course completion.</p>
          </div>
          <div className="rounded-xl border border-neutral-200 bg-white p-4">
            <p className="font-semibold text-neutral-900">Issuer</p>
            <p className="mt-1 text-neutral-600">SOLL Network</p>
          </div>
          <div className="rounded-xl border border-neutral-200 bg-white p-4">
            <p className="font-semibold text-neutral-900">Issuance status</p>
            <p className="mt-1 text-neutral-600">Preview only. No credential or blockchain transaction has been created.</p>
          </div>
        </section>
      </main>

      <style jsx global>{`
        @page { size: A4 landscape; margin: 10mm; }
        @media print {
          body { background: #fff !important; }
          body * { visibility: hidden; }
          .certificate-print-area, .certificate-print-area * { visibility: visible; }
        }
      `}</style>
    </DashboardShell>
  );
}
