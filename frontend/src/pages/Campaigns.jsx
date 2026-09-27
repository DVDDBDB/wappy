import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Plus, Send, ChevronRight } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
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

const MAX_RECIPIENTS = 10;

function StatusBadge({ status }) {
  const map = {
    draft: "border-neutral-200 bg-neutral-100 text-neutral-700",
    sent: "border-emerald-200 bg-emerald-50 text-emerald-800",
    completed_with_failures: "border-amber-200 bg-amber-50 text-amber-900",
  };
  const label = status === "completed_with_failures" ? "Completed w/ failures" : status;
  return (
    <Badge className={`border ${map[status] || "border-neutral-200"}`} variant="outline">
      {label}
    </Badge>
  );
}

export default function Campaigns() {
  const [campaigns, setCampaigns] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [contacts, setContacts] = useState([]);
  const [loading, setLoading] = useState(false);

  const [wizardOpen, setWizardOpen] = useState(false);
  const [step, setStep] = useState(1);
  const [name, setName] = useState("");
  const [templateKey, setTemplateKey] = useState("");
  const [selectedIds, setSelectedIds] = useState([]);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [pendingCampaignId, setPendingCampaignId] = useState(null);
  const [sending, setSending] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [c, t, con] = await Promise.all([
        api.get("/campaigns"),
        api.get("/templates"),
        api.get("/contacts"),
      ]);
      setCampaigns(c.data.campaigns || []);
      setTemplates(t.data.templates || []);
      setContacts(con.data.contacts || []);
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const sendableTemplates = useMemo(
    () => templates.filter((t) => t.sendable),
    [templates],
  );
  const optedInContacts = useMemo(
    () => contacts.filter((c) => c.opt_in_status === "active"),
    [contacts],
  );

  const resetWizard = () => {
    setStep(1);
    setName("");
    setTemplateKey("");
    setSelectedIds([]);
    setPendingCampaignId(null);
  };

  const openWizard = () => {
    resetWizard();
    setWizardOpen(true);
  };

  const toggleContact = (id) => {
    setSelectedIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= MAX_RECIPIENTS) {
        toast.error(`Only ${MAX_RECIPIENTS} recipients per campaign in this phase.`);
        return prev;
      }
      return [...prev, id];
    });
  };

  const template = useMemo(() => {
    if (!templateKey) return null;
    const [n, l] = templateKey.split("::");
    return sendableTemplates.find((t) => t.name === n && t.language === l);
  }, [templateKey, sendableTemplates]);

  const createDraft = async () => {
    const [n, l] = templateKey.split("::");
    try {
      const { data } = await api.post("/campaigns", {
        name: name.trim(),
        template_name: n,
        template_language: l,
        contact_ids: selectedIds,
      });
      setPendingCampaignId(data.campaign.id);
      setConfirmOpen(true);
    } catch (err) {
      toast.error(formatApiError(err));
    }
  };

  const confirmSend = async () => {
    if (!pendingCampaignId) return;
    setSending(true);
    try {
      const { data } = await api.post(`/campaigns/${pendingCampaignId}/send`);
      toast.success(
        `Sent: ${data.campaign.counts.sent}, Failed: ${data.campaign.counts.failed}`,
      );
      setConfirmOpen(false);
      setWizardOpen(false);
      resetWizard();
      await loadAll();
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setSending(false);
    }
  };

  const canGoStep2 = name.trim().length > 0 && templateKey;
  const canGoStep3 = selectedIds.length > 0 && selectedIds.length <= MAX_RECIPIENTS;

  return (
    <div className="space-y-6" data-testid="campaigns-page">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Campaigns</h1>
          <p className="mt-1 text-sm text-neutral-500">Send an approved template to up to 10 opted-in contacts.</p>
        </div>
        <Button onClick={openWizard} className="bg-emerald-600 hover:bg-emerald-700" data-testid="new-campaign-button">
          <Plus className="h-4 w-4" /> New campaign
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>All campaigns</CardTitle>
          <CardDescription>{campaigns.length} total</CardDescription>
        </CardHeader>
        <CardContent>
          {campaigns.length === 0 && !loading ? (
            <div className="rounded-md border border-dashed border-neutral-300 bg-neutral-50 py-10 text-center" data-testid="campaigns-empty">
              <p className="text-sm text-neutral-600">No campaigns yet. Click "New campaign" to send your first blast.</p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Template</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Sent</TableHead>
                  <TableHead>Delivered</TableHead>
                  <TableHead>Read</TableHead>
                  <TableHead>Failed</TableHead>
                  <TableHead>Created</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {campaigns.map((c) => (
                  <TableRow key={c.id} data-testid={`campaign-row-${c.id}`} className="cursor-pointer hover:bg-neutral-50">
                    <TableCell className="font-medium">
                      <Link to={`/campaigns/${c.id}`} className="hover:underline">{c.name}</Link>
                    </TableCell>
                    <TableCell className="text-xs text-neutral-600">{c.template_name} ({c.template_language})</TableCell>
                    <TableCell><StatusBadge status={c.status} /></TableCell>
                    <TableCell>{c.counts.sent + c.counts.delivered + c.counts.read}</TableCell>
                    <TableCell>{c.counts.delivered + c.counts.read}</TableCell>
                    <TableCell>{c.counts.read}</TableCell>
                    <TableCell>{c.counts.failed}</TableCell>
                    <TableCell className="text-xs text-neutral-600">{c.created_at ? new Date(c.created_at).toLocaleString() : "—"}</TableCell>
                    <TableCell><Link to={`/campaigns/${c.id}`}><ChevronRight className="h-4 w-4 text-neutral-400" /></Link></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Dialog open={wizardOpen} onOpenChange={setWizardOpen}>
        <DialogContent className="sm:max-w-xl" data-testid="campaign-wizard-dialog">
          <DialogHeader>
            <DialogTitle>New campaign — step {step} of 3</DialogTitle>
            <DialogDescription>
              {step === 1 && "Name your campaign and pick an approved template."}
              {step === 2 && `Pick up to ${MAX_RECIPIENTS} opted-in recipients.`}
              {step === 3 && "Review and confirm."}
            </DialogDescription>
          </DialogHeader>

          {step === 1 && (
            <div className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="cname">Campaign name</Label>
                <Input id="cname" value={name} onChange={(e) => setName(e.target.value)} data-testid="wizard-name-input" />
              </div>
              <div className="space-y-2">
                <Label>Template</Label>
                <Select value={templateKey} onValueChange={setTemplateKey} disabled={sendableTemplates.length === 0}>
                  <SelectTrigger data-testid="wizard-template-select">
                    <SelectValue placeholder={sendableTemplates.length ? "Select an approved template" : "No sendable templates yet — sync in Settings"} />
                  </SelectTrigger>
                  <SelectContent>
                    {sendableTemplates.map((t) => (
                      <SelectItem key={`${t.name}::${t.language}`} value={`${t.name}::${t.language}`}>
                        {t.name} ({t.language})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                {template?.body_preview && (
                  <p className="rounded-md border border-neutral-200 bg-neutral-50 p-3 text-xs text-neutral-700">{template.body_preview}</p>
                )}
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <p className="text-sm text-neutral-600">Only opted-in contacts are listed.</p>
                <span className="text-sm font-medium" data-testid="wizard-selected-count">
                  {selectedIds.length}/{MAX_RECIPIENTS} selected
                </span>
              </div>
              <div className="max-h-72 overflow-y-auto rounded-md border border-neutral-200">
                {optedInContacts.length === 0 ? (
                  <p className="p-6 text-center text-sm text-neutral-500">No opted-in contacts. Add or activate contacts first.</p>
                ) : (
                  optedInContacts.map((c) => {
                    const checked = selectedIds.includes(c.id);
                    return (
                      <label
                        key={c.id}
                        htmlFor={`rec-${c.id}`}
                        className={`flex cursor-pointer items-center gap-3 border-b border-neutral-100 px-3 py-2 text-sm hover:bg-neutral-50 ${checked ? "bg-emerald-50" : ""}`}
                        data-testid={`wizard-recipient-${c.id}`}
                      >
                        <Checkbox
                          id={`rec-${c.id}`}
                          checked={checked}
                          onCheckedChange={() => toggleContact(c.id)}
                        />
                        <span className="flex-1">{c.name}</span>
                        <span className="font-mono text-xs text-neutral-500">{c.whatsapp_number}</span>
                      </label>
                    );
                  })
                )}
              </div>
            </div>
          )}

          {step === 3 && template && (
            <div className="space-y-3 text-sm" data-testid="wizard-preview">
              <div className="rounded-md border border-neutral-200 bg-neutral-50 p-3">
                <p className="text-xs uppercase tracking-wider text-neutral-500">Template body</p>
                <p className="mt-1 whitespace-pre-wrap text-neutral-800">{template.body_preview}</p>
              </div>
              <div>
                <p className="text-xs uppercase tracking-wider text-neutral-500">Recipients ({selectedIds.length})</p>
                <ul className="mt-1 max-h-40 overflow-y-auto rounded-md border border-neutral-200 bg-white">
                  {optedInContacts
                    .filter((c) => selectedIds.includes(c.id))
                    .map((c) => (
                      <li key={c.id} className="flex justify-between border-b border-neutral-100 px-3 py-1.5 text-xs last:border-b-0">
                        <span>{c.name}</span>
                        <span className="font-mono text-neutral-500">{c.whatsapp_number}</span>
                      </li>
                    ))}
                </ul>
              </div>
            </div>
          )}

          <DialogFooter className="flex items-center justify-between">
            <Button variant="ghost" onClick={() => setWizardOpen(false)} data-testid="wizard-cancel-button">Cancel</Button>
            <div className="flex gap-2">
              {step > 1 && (
                <Button variant="outline" onClick={() => setStep((s) => Math.max(1, s - 1))} data-testid="wizard-back-button">
                  Back
                </Button>
              )}
              {step < 3 && (
                <Button
                  onClick={() => setStep((s) => s + 1)}
                  disabled={(step === 1 && !canGoStep2) || (step === 2 && !canGoStep3)}
                  className="bg-emerald-600 hover:bg-emerald-700"
                  data-testid="wizard-next-button"
                >
                  Next
                </Button>
              )}
              {step === 3 && (
                <Button onClick={createDraft} className="bg-emerald-600 hover:bg-emerald-700" data-testid="wizard-send-button">
                  <Send className="h-4 w-4" /> Send now
                </Button>
              )}
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent data-testid="campaign-confirm-dialog">
          <AlertDialogHeader>
            <AlertDialogTitle>Send to {selectedIds.length} recipient{selectedIds.length === 1 ? "" : "s"} now?</AlertDialogTitle>
            <AlertDialogDescription>
              Each recipient will receive the "{template?.name}" template via WhatsApp. This can't be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel data-testid="campaign-confirm-cancel">Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={confirmSend}
              disabled={sending}
              className="bg-emerald-600 hover:bg-emerald-700"
              data-testid="campaign-confirm-send"
            >
              {sending ? "Sending…" : "Confirm & Send"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
