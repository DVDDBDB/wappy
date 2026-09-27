import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { formatDistanceToNow } from "date-fns";
import { Users, MessageSquare, Send, CheckCheck, AlertTriangle, Radio } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import api from "@/lib/api";
import { formatApiError } from "@/lib/formatError";

function ConnBadge({ status }) {
  if (status === "connected") {
    return <Badge className="border-emerald-200 bg-emerald-50 text-emerald-800" variant="outline">Connected</Badge>;
  }
  if (status === "error") {
    return <Badge className="border-red-200 bg-red-50 text-red-800" variant="outline">Error</Badge>;
  }
  return <Badge className="border-amber-200 bg-amber-50 text-amber-900" variant="outline">Not configured</Badge>;
}

function StatCard({ label, value, Icon, tone, testid }) {
  const toneCls = tone === "emerald"
    ? "bg-emerald-50 text-emerald-700"
    : tone === "sky"
    ? "bg-sky-50 text-sky-700"
    : tone === "red"
    ? "bg-red-50 text-red-700"
    : "bg-neutral-100 text-neutral-700";
  return (
    <Card>
      <CardContent className="flex items-center gap-4 py-5">
        <div className={`flex h-10 w-10 items-center justify-center rounded-md ${toneCls}`}>
          <Icon className="h-5 w-5" />
        </div>
        <div>
          <p className="text-xs uppercase tracking-wider text-neutral-500">{label}</p>
          <p className="text-2xl font-semibold text-neutral-900" data-testid={testid}>{value}</p>
        </div>
      </CardContent>
    </Card>
  );
}

function fmtRel(iso) {
  if (!iso) return "";
  try { return formatDistanceToNow(new Date(iso), { addSuffix: true }); } catch (_e) { return ""; }
}

export default function Dashboard() {
  const [data, setData] = useState(null);
  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/dashboard/metrics");
      setData(data);
    } catch (err) {
      toast.error(formatApiError(err));
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const t = data?.totals || {};
  const conn = data?.connection_status || "not_configured";

  return (
    <div className="space-y-6" data-testid="dashboard-page">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Dashboard</h1>
          <p className="mt-1 text-sm text-neutral-500">Live snapshot of your WhatsApp workspace.</p>
        </div>
        <div className="flex items-center gap-2" data-testid="dashboard-connection">
          <Radio className="h-4 w-4 text-neutral-500" />
          <span className="text-sm text-neutral-600">WhatsApp:</span>
          <ConnBadge status={conn} />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <StatCard label="Contacts" value={t.contacts ?? 0} Icon={Users} testid="stat-contacts" />
        <StatCard label="Conversations" value={t.conversations ?? 0} Icon={MessageSquare} testid="stat-conversations" />
        <StatCard label="Sent" value={t.sent ?? 0} Icon={Send} testid="stat-sent" />
        <StatCard label="Delivered" value={t.delivered ?? 0} Icon={CheckCheck} tone="emerald" testid="stat-delivered" />
        <StatCard label="Read" value={t.read ?? 0} Icon={CheckCheck} tone="sky" testid="stat-read" />
        <StatCard label="Failed" value={t.failed ?? 0} Icon={AlertTriangle} tone="red" testid="stat-failed" />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Recent conversations</CardTitle>
          <CardDescription>Your five most recent WhatsApp threads.</CardDescription>
        </CardHeader>
        <CardContent>
          {!data?.recent_conversations?.length ? (
            <p className="rounded-md border border-dashed border-neutral-300 bg-neutral-50 py-8 text-center text-sm text-neutral-500" data-testid="dashboard-recent-empty">
              No conversations yet. Incoming WhatsApp messages will appear here.
            </p>
          ) : (
            <ul className="divide-y divide-neutral-100">
              {data.recent_conversations.map((c) => (
                <li key={c.conversation_id}>
                  <Link
                    to="/inbox"
                    className="flex items-center justify-between gap-4 px-1 py-3 hover:bg-neutral-50"
                    data-testid={`dashboard-recent-${c.conversation_id}`}
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-neutral-900">{c.contact_name}</p>
                      <p className="truncate font-mono text-[11px] text-neutral-500">{c.whatsapp_number}</p>
                      <p className="mt-0.5 truncate text-xs text-neutral-500">{c.preview || " "}</p>
                    </div>
                    <span className="shrink-0 text-xs text-neutral-500">{fmtRel(c.last_message_at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
