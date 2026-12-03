"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { apiRequest, saveCsrfToken, ApiError } from "@/lib/api";

type AuthResponse = {
  user: { id: string; email: string };
  csrf_token: string;
};

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("sollnetwork@gmail.com");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await apiRequest<AuthResponse>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      saveCsrfToken(result.csrf_token);
      router.replace("/onboarding");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not sign in.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#f5f5ef] px-5 py-10">
      <section className="w-full max-w-md rounded-[26px] border border-[#e3e7de] bg-[#fbfcf8] p-7 shadow-sm sm:p-9">
        <div className="mb-8 flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-[13px] bg-[#173b30] text-lg font-black text-[#c9ef78]">S.</span>
          <div>
            <p className="text-lg font-extrabold tracking-tight text-[#173b30]">SOLL</p>
            <p className="text-[10px] font-semibold uppercase tracking-[.18em] text-[#879188]">Credential infrastructure</p>
          </div>
        </div>
        <p className="text-[10px] font-bold uppercase tracking-[.2em] text-[#66836d]">Private workspace</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-[-.05em] text-[#18392c]">SOLL owner sign in</h1>
        <p className="mt-3 text-sm leading-6 text-[#78857a]">
          Access is limited to the two authorised SOLL operators. Enter your authorised email and the shared workspace password.
        </p>
        <form onSubmit={signIn} className="mt-7 space-y-4">
          <label className="block text-sm font-medium text-[#294334]">
            Authorised email
            <input
              type="email"
              required
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value.trim())}
              className="mt-2 w-full rounded-xl border border-[#dce3d8] bg-white px-4 py-3 text-sm outline-none focus:border-[#668b6a]"
              placeholder="sollnetwork@gmail.com"
            />
          </label>
          <label className="block text-sm font-medium text-[#294334]">
            Workspace password
            <input
              type="password"
              required
              minLength={16}
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="mt-2 w-full rounded-xl border border-[#dce3d8] bg-white px-4 py-3 text-sm outline-none focus:border-[#668b6a]"
              placeholder="Enter shared workspace password"
            />
          </label>
          <button disabled={busy} className="w-full rounded-xl bg-[#173b30] px-5 py-3.5 text-sm font-semibold text-white disabled:opacity-60">
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
        {error && <p role="alert" className="mt-4 rounded-xl bg-red-50 p-3 text-sm text-red-700">{error}</p>}
        <p className="mt-8 text-xs leading-5 text-[#9aa39a]">No public registration. Access is restricted to approved email addresses.</p>
      </section>
    </main>
  );
}
