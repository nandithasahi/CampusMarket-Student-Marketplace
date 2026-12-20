import { useEffect, useRef, useState, type FormEvent } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { getStoredTokens } from "../api/client";
import { chatApi, type MessageItemResponse } from "../api/endpoints";
import { useAuth } from "../auth/AuthContext";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";

const WS_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ?? "http://localhost:8000"
).replace(/^http/, "ws");

export function ChatPage() {
  const { conversationId } = useParams<{ conversationId?: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [liveMessages, setLiveMessages] = useState<MessageItemResponse[]>([]);
  const [body, setBody] = useState("");
  const [wsError, setWsError] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  const convosQuery = useQuery({
    queryKey: ["conversations"],
    queryFn: () => chatApi.listConversations(),
  });

  const activeId = conversationId ?? convosQuery.data?.[0]?.id;

  const messagesQuery = useQuery({
    queryKey: ["messages", activeId],
    queryFn: () => chatApi.listMessages(activeId!),
    enabled: Boolean(activeId),
  });

  useEffect(() => {
    if (messagesQuery.data?.items) {
      setLiveMessages([...messagesQuery.data.items].reverse());
    }
  }, [messagesQuery.data]);

  useEffect(() => {
    if (!activeId) return;
    const { accessToken } = getStoredTokens();
    if (!accessToken) return;

    const ws = new WebSocket(
      `${WS_BASE_URL}/api/v1/ws/conversations/${activeId}?token=${encodeURIComponent(accessToken)}`
    );
    wsRef.current = ws;
    setWsError(null);

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data) as MessageItemResponse & { error?: string };
        if (data.error) {
          setWsError(data.error);
          return;
        }
        setLiveMessages((prev) =>
          prev.some((m) => m.id === data.id) ? prev : [...prev, data]
        );
      } catch {
        // Ignore malformed frame
      }
    };

    ws.onerror = () => setWsError("Live connection interrupted. Messages will still send via HTTP.");

    return () => {
      ws.close();
      wsRef.current = null;
    };
  }, [activeId]);

  const handleSend = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeId || !body.trim()) return;
    const text = body.trim();
    setBody("");

    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ body: text }));
    } else {
      const sent = await chatApi.sendMessage(activeId, text);
      setLiveMessages((prev) => [...prev, sent]);
    }
  };

  if (convosQuery.isLoading) return <LoadingState message="Loading conversations..." />;
  if (convosQuery.isError) {
    return (
      <ErrorState
        message="Could not load conversations."
        onRetry={() => void convosQuery.refetch()}
      />
    );
  }

  const convos = convosQuery.data ?? [];
  if (convos.length === 0) {
    return (
      <EmptyState
        title="No messages yet"
        description="Open any listing and click 'Message Seller' to start a conversation."
      />
    );
  }

  return (
    <div style={{ display: "grid", gridTemplateColumns: "240px 1fr", gap: "1rem" }}>
      <aside className="card" style={{ padding: "0.75rem" }}>
        <h2 style={{ margin: "0 0 0.75rem", fontSize: "1rem" }}>Conversations</h2>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
          {convos.map((c) => (
            <button
              key={c.id}
              type="button"
              className={`btn ${c.id === activeId ? "" : "btn-secondary"}`}
              style={{ justifyContent: "flex-start", fontSize: "0.85rem" }}
              onClick={() => navigate(`/chat/${c.id}`)}
            >
              Listing #{c.listing_id.slice(0, 8)}
            </button>
          ))}
        </div>
      </aside>

      <section className="card" style={{ display: "flex", flexDirection: "column", minHeight: 420 }}>
        <h2 style={{ margin: "0 0 0.75rem", fontSize: "1.05rem" }}>Chat</h2>
        {wsError && <div className="error-box">{wsError}</div>}
        <div style={{ flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", gap: "0.5rem", marginBottom: "0.75rem" }}>
          {liveMessages.map((m) => {
            const mine = m.sender_id === user?.id;
            return (
              <div
                key={m.id}
                style={{
                  alignSelf: mine ? "flex-end" : "flex-start",
                  background: mine ? "var(--primary)" : "#f1f5f9",
                  color: mine ? "#fff" : "var(--text)",
                  padding: "0.5rem 0.75rem",
                  borderRadius: 10,
                  maxWidth: "75%",
                }}
              >
                <div>{m.body}</div>
              </div>
            );
          })}
        </div>
        <form onSubmit={handleSend} style={{ display: "flex", gap: "0.5rem" }}>
          <input
            className="input"
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Write a message..."
            maxLength={2000}
          />
          <button type="submit" className="btn">
            Send
          </button>
        </form>
      </section>
    </div>
  );
}
