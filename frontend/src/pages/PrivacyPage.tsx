import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { apiFetch, clearStoredTokens } from "../api/client";
import { useAuth } from "../auth/AuthContext";

export function PrivacyPage() {
  const { user, refreshUser } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleDeleteAccount = async () => {
    const confirmed = window.confirm(
      "Are you sure you want to permanently delete your CampusMarket account?"
    );
    if (!confirmed) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch("/api/v1/auth/me", { method: "DELETE", auth: true });
      clearStoredTokens();
      await refreshUser();
      navigate("/");
    } catch (err) {
      setError((err as Error).message || "Could not delete account.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card" style={{ maxWidth: 720, margin: "1rem auto" }}>
      <h1 style={{ marginTop: 0 }}>Privacy Policy</h1>
      <p>
        CampusMarket is a student-only marketplace built with privacy and data
        minimization in mind.
      </p>
      <h2>What We Store</h2>
      <ul>
        <li>Your verified college email, display name, and an Argon2id password hash.</li>
        <li>Your listings, reviews, reports, and marketplace chat messages in PostgreSQL.</li>
        <li>Listing photos ONLY in S3-compatible object storage (MinIO / Cloudflare R2), never inside the database.</li>
      </ul>
      <h2>AI &amp; Third-Party Boundary</h2>
      <p>
        When optional AI features are enabled using Gemini free tier,{" "}
        <strong>only public listing photos, titles, descriptions, and categories</strong>{" "}
        are sent. Private chat messages, emails, and passwords are never sent to any external LLM.
      </p>
      <h2>Your Data &amp; Account Deletion</h2>
      <p>You can permanently delete your account and revoke all active sessions at any time.</p>
      {error && <div className="error-box">{error}</div>}
      {user ? (
        <button
          type="button"
          className="btn btn-danger"
          disabled={busy}
          onClick={() => void handleDeleteAccount()}
        >
          {busy ? "Deleting..." : "Delete My Account"}
        </button>
      ) : (
        <p style={{ color: "var(--muted)", fontSize: "0.9rem" }}>
          Log in to manage or delete your account.
        </p>
      )}
    </div>
  );
}
