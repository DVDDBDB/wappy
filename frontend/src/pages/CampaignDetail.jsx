import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Check, CheckCheck, AlertTriangle, Clock } from "lucide-react";
import { toast } from "sonner";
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

function statusIcon(status) {
  switch (status) {
    case "read":
      return <CheckCheck className="h-3.5 w-3.5 text-sky-500" />;
    case "delivered":
      return <CheckCheck className="h-3.5 w-3.5 text-neutral-400" />;
    case "sent":
      return <Check className="h-3.5 w-3.5 text-neutral-400" />;
    case "failed":
      return <AlertTriangle className="h-3.5 w-3.5 text-red-500" />;
    default:
      return <Clock className="h-3.5 w-3.5 text-neutral-400" />;
  }
}

function Stat({ label, value, tone }) {
  const cls = tone === "emerald"
    ? "text-emerald-700"
    : tone === "sky"
    ? "text-sky-700"
    : tone === "red"
    ? "text-red-700"
    : "text-neutral-900";
  return (
    <div className="rounded-md border border-neutral-200 bg-white p-4">
      <p className="text-xs uppercase tracking-wider text-neutral-500">{label}</p>
      <p className={`mt-1 text-2xl font-semibold ${cls}`} data-testid={`stat-${label.toLowerCase()}`}>{value}</p>
    </div>
  );
}

export default function CampaignDetail() {
  const { id } = useParams();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    try {
      const { data } = await api.get(`/campaigns/${id}`);
      setData(data);
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  if (loading) {
    return <p className="text-sm text-neutral-500">Loading…</p>;
  }
  if (!data) {
    return (
      <div>
        <Link to="/campaigns" className="text-sm text-emerald-700">← Back</Link>
        <p className="mt-4 text-sm text-neutral-500">Campaign not found.</p>
      </div>
    );
  }
  const { campaign, recipients } = data;
  return (
    <div className="space-y-6" data-testid="campaign-detail-page">
      <div>
        <Link to="/campaigns" className="inline-flex items-center gap-1 text-sm text-emerald-700 hover:underline" data-testid="campaign-back-link">
          <ArrowLeft className="h-4 w-4" /> Back to campaigns
        </Link>
      </div>
      <div>
        <h1 className="text-3xl font-semibold tracking-tight" data-testid="campaign-name">{campaign.name}</h1>
        <p className="mt-1 text-sm text-neutral-500">
          Template <span className="font-medium">{campaign.template_name}</span> ({campaign.template_language}) —{" "}
          <Badge variant="outline" className="border-neutral-200">{campaign.status}</Badge>
          {campaign.sent_at ? ` — sent ${new Date(campaign.sent_at).toLocaleString()}` : ""}
        </p>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <Stat label="Total" value={campaign.counts.total} />
        <Stat label="Sent" value={campaign.counts.sent} />
        <Stat label="Delivered" value={campaign.counts.delivered} tone="emerald" />
        <Stat label="Read" value={campaign.counts.read} tone="sky" />
        <Stat label="Failed" value={campaign.counts.failed} tone="red" />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Recipients</CardTitle>
          <CardDescription>Per-recipient delivery status. Updates as webhook events arrive.</CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Contact</TableHead>
                <TableHead>WhatsApp number</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Sent at</TableHead>
                <TableHead>Notes</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {recipients.map((r) => (
                <TableRow key={r.id} data-testid={`recipient-row-${r.contact_id}`}>
                  <TableCell className="font-medium">{r.name}</TableCell>
                  <TableCell className="font-mono text-xs">{r.whatsapp_number}</TableCell>
                  <TableCell>
                    <span className="inline-flex items-center gap-1">
                      {statusIcon(r.status)}
                      <span className="capitalize">{r.status}</span>
                    </span>
                  </TableCell>
                  <TableCell className="text-xs text-neutral-600">{r.sent_at ? new Date(r.sent_at).toLocaleString() : "—"}</TableCell>
                  <TableCell className="text-xs text-red-700">{r.error_message || ""}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
