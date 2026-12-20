import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { authApi } from "../api/endpoints";
import { useAuth } from "../auth/AuthContext";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(email, password);
      navigate(from, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not log in.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="card" style={{ maxWidth: 420, margin: "2rem auto" }}>
      <h1 style={{ marginTop: 0 }}>Log in</h1>
      {error && <div className="error-box">{error}</div>}
      <form onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="login-email">College Email</label>
          <input
            id="login-email"
            className="input"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@university.edu"
          />
        </div>
        <div className="field">
          <label htmlFor="login-password">Password</label>
          <input
            id="login-password"
            className="input"
            type="password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <button type="submit" className="btn" style={{ width: "100%" }} disabled={submitting}>
          {submitting ? "Logging in..." : "Log in"}
        </button>
      </form>
      <p style={{ marginBottom: 0, fontSize: "0.9rem" }}>
        New here? <Link to="/register">Create a student account</Link>
      </p>
    </div>
  );
}

export function RegisterPage() {
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      const res = await authApi.register({ email, full_name: fullName, password });
      setSuccess(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Registration failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="card" style={{ maxWidth: 420, margin: "2rem auto" }}>
      <h1 style={{ marginTop: 0 }}>Sign up</h1>
      <p style={{ color: "var(--muted)", fontSize: "0.9rem" }}>
        Use your college email (<code>.edu</code>, <code>.ac.in</code>, or <code>.edu.in</code>).
      </p>
      {error && <div className="error-box">{error}</div>}
      {success && (
        <div className="card" style={{ background: "#dcfce7", color: "#166534", marginBottom: "1rem" }}>
          {success} <Link to="/verify-email">Verify token</Link>
        </div>
      )}
      <form onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="reg-name">Full Name</label>
          <input
            id="reg-name"
            className="input"
            required
            minLength={2}
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="reg-email">College Email</label>
          <input
            id="reg-email"
            className="input"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="alex@stanford.edu"
          />
        </div>
        <div className="field">
          <label htmlFor="reg-password">Password (min 8 chars)</label>
          <input
            id="reg-password"
            className="input"
            type="password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <button type="submit" className="btn" style={{ width: "100%" }} disabled={submitting}>
          {submitting ? "Creating account..." : "Create account"}
        </button>
      </form>
      <p style={{ marginBottom: 0, fontSize: "0.9rem" }}>
        Already verified? <Link to="/login">Log in</Link>
      </p>
    </div>
  );
}

export function VerifyEmailPage() {
  const [searchParams] = useSearchParams();
  const [token, setToken] = useState(searchParams.get("token") ?? "");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      const res = await authApi.verifyEmail(token.trim());
      setSuccess(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Verification failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="card" style={{ maxWidth: 420, margin: "2rem auto" }}>
      <h1 style={{ marginTop: 0 }}>Verify Email</h1>
      {error && <div className="error-box">{error}</div>}
      {success && (
        <div className="card" style={{ background: "#dcfce7", color: "#166534", marginBottom: "1rem" }}>
          {success} <Link to="/login">Log in now</Link>
        </div>
      )}
      <form onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="verify-token">Verification Token</label>
          <input
            id="verify-token"
            className="input"
            required
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder="Paste token from email"
          />
        </div>
        <button type="submit" className="btn" style={{ width: "100%" }} disabled={submitting}>
          {submitting ? "Verifying..." : "Verify email"}
        </button>
      </form>
    </div>
  );
}
