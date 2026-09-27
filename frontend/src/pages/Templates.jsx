import { useEffect, useState } from "react";
import { toast } from "sonner";
import { RefreshCcw } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import api from "@/lib/api";
import { formatApiError } from "@/lib/formatError";

function StatusBadge({ status }) {
  const map = {
    APPROVED: "border-emerald-200 bg-emerald-50 text-emerald-800",
    PENDING: "border-amber-200 bg-amber-50 text-amber-800",
    REJECTED: "border-red-200 bg-red-50 text-red-800",
  };
  return (
    <Badge className={`border ${map[status] || "border-neutral-200 bg-neutral-100 text-neutral-700"}`} variant="outline">
      {status || "UNKNOWN"}
    </Badge>
  );
}

export default function Templates() {
  const [templates, setTemplates] = useState([]);
  const [lastSyncedAt, setLastSyncedAt] = useState(null);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await api.get("/templates");
      setTemplates(data.templates || []);
      setLastSyncedAt(data.last_synced_at || null);
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setLoading(false);
    }
  };

  const syncNow = async () => {
    setSyncing(true);
    try {
      const { data } = await api.post("/settings/whatsapp/sync-templates");
      if (data.ok) {
        toast.success(`Synced ${data.synced} template(s)`);
      } else {
        toast.error(data.message || "Sync failed");
      }
      await load();
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setSyncing(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  return (
    <div className="space-y-6" data-testid="templates-page">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Templates</h1>
          <p className="mt-1 text-sm text-neutral-500">Approved variable-free templates can be sent in campaigns and Inbox replies.</p>
        </div>
        <Button variant="outline" onClick={syncNow} disabled={syncing} data-testid="templates-sync-button">
          <RefreshCcw className="h-4 w-4" /> {syncing ? "Syncing…" : "Sync from Meta"}
        </Button>
      </div>

      {lastSyncedAt && (
        <p className="text-xs text-neutral-500" data-testid="templates-last-synced">
          Last synced {new Date(lastSyncedAt).toLocaleString()}
        </p>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Synced templates</CardTitle>
          <CardDescription>Read-only. New templates are created in the Meta WhatsApp Manager, then synced here.</CardDescription>
        </CardHeader>
        <CardContent>
          {templates.length === 0 && !loading ? (
            <div className="rounded-md border border-dashed border-neutral-300 bg-neutral-50 py-10 text-center" data-testid="templates-empty">
              <p className="text-sm text-neutral-600">No templates synced yet — go to Settings → Sync Templates.</p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Language</TableHead>
                  <TableHead>Category</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Header</TableHead>
                  <TableHead>Body preview</TableHead>
                  <TableHead>Sendable</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {templates.map((t) => (
                  <TableRow key={`${t.name}::${t.language}`} data-testid={`template-row-${t.name}-${t.language}`}>
                    <TableCell className="font-medium">{t.name}</TableCell>
                    <TableCell>{t.language}</TableCell>
                    <TableCell>{t.category || "—"}</TableCell>
                    <TableCell><StatusBadge status={t.status} /></TableCell>
                    <TableCell className="text-xs text-neutral-600">{t.header_type || "—"}</TableCell>
                    <TableCell className="max-w-xs truncate text-xs text-neutral-600">{t.body_preview || "—"}</TableCell>
                    <TableCell>
                      {t.sendable ? (
                        <Badge className="border-emerald-200 bg-emerald-50 text-emerald-800" variant="outline">Sendable</Badge>
                      ) : (
                        <Badge className="border-neutral-200 bg-neutral-100 text-neutral-600" variant="outline">
                          {t.has_variables ? "Not sendable (variables)" : "Not sendable"}
                        </Badge>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
