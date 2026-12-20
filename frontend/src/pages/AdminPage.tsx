import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { moderationApi } from "../api/endpoints";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";

export function AdminPage() {
  const queryClient = useQueryClient();

  const reportsQuery = useQuery({
    queryKey: ["admin-reports"],
    queryFn: () => moderationApi.listReports(),
  });

  const auditQuery = useQuery({
    queryKey: ["admin-audit-logs"],
    queryFn: () => moderationApi.listAuditLogs(),
  });

  const resolveMutation = useMutation({
    mutationFn: ({
      reportId,
      status,
      archiveListing,
    }: {
      reportId: string;
      status: "resolved" | "dismissed";
      archiveListing: boolean;
    }) =>
      moderationApi.resolveReport(reportId, {
        status,
        resolution_note: status === "resolved" ? "Actioned by admin" : "Dismissed",
        archive_listing: archiveListing,
        deactivate_user: false,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-reports"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
    },
  });

  if (reportsQuery.isLoading) return <LoadingState message="Loading moderation queue..." />;
  if (reportsQuery.isError) {
    return (
      <ErrorState
        message={(reportsQuery.error as Error).message || "Admin access required."}
        onRetry={() => void reportsQuery.refetch()}
      />
    );
  }

  const reports = reportsQuery.data ?? [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      <h1>Moderation Queue</h1>

      {reports.length === 0 ? (
        <EmptyState title="No reports" description="All clear on campus!" />
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          {reports.map((r) => (
            <div key={r.id} className="card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>
                  {r.target_type.toUpperCase()} #{r.target_id.slice(0, 8)}
                </strong>
                <span className="badge badge-draft">{r.status}</span>
              </div>
              <p style={{ margin: "0.4rem 0" }}>{r.reason}</p>
              {r.status === "open" && (
                <div style={{ display: "flex", gap: "0.5rem" }}>
                  {r.target_type === "listing" && (
                    <button
                      type="button"
                      className="btn btn-danger"
                      onClick={() =>
                        resolveMutation.mutate({
                          reportId: r.id,
                          status: "resolved",
                          archiveListing: true,
                        })
                      }
                    >
                      Resolve &amp; Archive Listing
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() =>
                      resolveMutation.mutate({
                        reportId: r.id,
                        status: "dismissed",
                        archiveListing: false,
                      })
                    }
                  >
                    Dismiss
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      <section>
        <h2>Recent Audit Log</h2>
        <div className="card">
          {auditQuery.data?.length ? (
            <ul style={{ margin: 0, paddingLeft: "1.2rem" }}>
              {auditQuery.data.map((log) => (
                <li key={log.id} style={{ marginBottom: "0.35rem" }}>
                  <code>{log.action}</code> on {log.target_type} #{log.target_id.slice(0, 8)} —{" "}
                  {log.details}
                </li>
              ))}
            </ul>
          ) : (
            <p style={{ margin: 0, color: "var(--muted)" }}>No audit events yet.</p>
          )}
        </div>
      </section>
    </div>
  );
}
