"use client";

import Link from "next/link";
import { useState } from "react";
import { api, setToken } from "@/lib/api";

export default function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = mode === "signup" ? { email, password, name } : { email, password };
      const out = await api<{ token: string }>(`/auth/${mode}`, { body });
      setToken(out.token);
      window.location.href = "/";
    } catch (err: any) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="card stack" style={{ maxWidth: 400, margin: "48px auto" }}>
      <h1>{mode === "signup" ? "Create your workspace" : "Sign in"}</h1>
      <p className="muted small">
        {mode === "signup"
          ? "Research any industry in minutes, with every claim linked to its source."
          : "Welcome back."}
      </p>
      {mode === "signup" && (
        <input placeholder="Your name" value={name} onChange={(e) => setName(e.target.value)} />
      )}
      <input type="email" placeholder="Work email" value={email} onChange={(e) => setEmail(e.target.value)} required />
      <input
        type="password"
        placeholder={mode === "signup" ? "Password (8+ characters)" : "Password"}
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        minLength={mode === "signup" ? 8 : 1}
        required
      />
      {error && <p className="error small">{error}</p>}
      <button disabled={busy}>{mode === "signup" ? "Create account" : "Sign in"}</button>
      <p className="small muted">
        {mode === "signup" ? (
          <>Already have an account? <Link href="/login">Sign in</Link></>
        ) : (
          <>New here? <Link href="/signup">Create an account</Link></>
        )}
      </p>
    </form>
  );
}
