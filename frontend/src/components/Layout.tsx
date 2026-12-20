import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { subscribeServerWaking } from "../api/client";
import { useAuth } from "../auth/AuthContext";

export function Layout({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const [serverWaking, setServerWaking] = useState(false);

  useEffect(() => subscribeServerWaking(setServerWaking), []);

  return (
    <div>
      {serverWaking && (
        <div className="waking-banner" role="status">
          Waking up the CampusMarket server (free-tier cold start can take 20–40s)...
        </div>
      )}
      <header className="navbar">
        <div className="container navbar-inner">
          <Link to="/" className="brand">
            CampusMarket
          </Link>
          <nav className="nav-links">
            <Link to="/">Browse</Link>
            {user ? (
              <>
                <Link to="/chat">Messages</Link>
                {user.role === "admin" && <Link to="/admin">Admin</Link>}
                <Link to="/sell" className="btn">
                  + Post Listing
                </Link>
                <span style={{ fontSize: "0.85rem", color: "var(--muted)" }}>
                  {user.full_name}
                </span>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => void logout()}
                >
                  Log out
                </button>
              </>
            ) : (
              <>
                <Link to="/login">Log in</Link>
                <Link to="/register" className="btn">
                  Sign up
                </Link>
              </>
            )}
          </nav>
        </div>
      </header>
      <main className="container">{children}</main>
      <footer
        className="container"
        style={{
          marginTop: "2rem",
          paddingTop: "1rem",
          borderTop: "1px solid var(--border)",
          fontSize: "0.85rem",
          color: "var(--muted)",
          display: "flex",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: "0.5rem",
        }}
      >
        <span>CampusMarket — Verified Student Marketplace</span>
        <Link to="/privacy">Privacy</Link>
      </footer>
    </div>
  );
}
