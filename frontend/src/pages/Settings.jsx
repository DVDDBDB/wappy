import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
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
import { RefreshCcw, Send, PlugZap, Trash2, AlertTriangle } from "lucide-react";
import api from "@/lib/api";
import { formatApiError } from "@/lib/formatError";

function StatusBadge({ status }) {
  const map = {
    connected: { label: "Connected", cls: "bg-emerald-100 text-emerald-800 border-emerald-200" },
    not_configured: { label: "Not configured", cls: "bg-amber-100 text-amber-800 border-amber-200" },
    error: { label: "Error", cls: "bg-red-100 text-red-800 border-red-200" },
  };
  const v = map[status] || map.not_configured;
  return (
    <Badge className={`border ${v.cls}`} data-testid="whatsapp-status-badge">
      {v.label}
    </Badge>
  );
}

function Row({ label, value, testid, mono }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-neutral-100 py-3 last:border-b-0">
      <span className="text-sm text-neutral-500">{label}</span>
      <span className={`text-sm text-neutral-900 ${mono ? "font-mono" : ""}`} data-testid={testid}>
        {value || <span className="text-neutral-400">—</span>}
      </span>
    </div>
  );
}

export default function Settings() {
  const [status, setStatus] = useState(null);
  const [templates, setTemplates] = useState([]);
  const [templatesSyncedAt, setTemplatesSyncedAt] = useState(null);
  const [testingConn, setTestingConn] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [sending, setSending] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [removeConfirmOpen, setRemoveConfirmOpen] = useState(false);

  const [recipient, setRecipient] = useState("");
  const [messageType, setMessageType] = useState("template");
  const [templateKey, setTemplateKey] = useState("");
  const [text, setText] = useState("");

  const loadStatus = async () => {
    try {
      const { data } = await api.get("/settings/whatsapp/status");
      setStatus(data);
    } catch (err) {
      toast.error(formatApiError(err));
    }
  };

  const loadTemplates = async () => {
    try {
      const { data } = await api.get("/settings/whatsapp/templates");
      setTemplates(data.templates || []);
      setTemplatesSyncedAt(data.last_synced_at || null);
    } catch (err) {
      // ignore silently — templates are optional
    }
  };

  useEffect(() => {
    loadStatus();
    loadTemplates();
  }, []);

  const testConnection = async () => {
    setTestingConn(true);
    try {
      const { data } = await api.post("/settings/whatsapp/test-connection");
      if (data.ok) {
        toast.success(data.message || "Connected");
      } else {
        toast.error(data.message || "Test connection failed");
      }
      await loadStatus();
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setTestingConn(false);
    }
  };

  const syncTemplates = async () => {
    setSyncing(true);
    try {
      const { data } = await api.post("/settings/whatsapp/sync-templates");
      if (data.ok) {
        toast.success(`Synced ${data.synced} template(s)`);
      } else {
        toast.error(data.message || "Sync failed");
      }
      await loadTemplates();
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setSyncing(false);
    }
  };

  const removeDemo = async () => {
    setRemoving(true);
    try {
      const { data } = await api.post("/settings/demo-data/remove");
      toast.success(
        `Removed ${data.removed?.contacts || 0} contact(s), ${data.removed?.conversations || 0} conversation(s), ${data.removed?.messages || 0} message(s).`
      );
      setRemoveConfirmOpen(false);
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setRemoving(false);
    }
  };

  const sendTest = async () => {
    setSending(true);
    try {
      const payload = { recipient, message_type: messageType };
      if (messageType === "template") {
        const [name, language] = (templateKey || "").split("::");
        payload.template_name = name;
        payload.template_language = language;
      } else {
        payload.text = text;
      }
      const { data } = await api.post("/settings/whatsapp/send-test-message", payload);
      if (data.ok) {
        toast.success(`Sent — Meta message id: ${data.message_id || "n/a"}`);
      } else {
        toast.error(data.message || "Send failed");
      }
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setSending(false);
    }
  };

  const availableTemplates = templates.filter(
    (t) => t.status === "APPROVED" && !t.has_variables
  );
  const configured = status?.status === "connected";

  return (
    <div className="space-y-6" data-testid="settings-page">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">WhatsApp Connection</h1>
        <p className="mt-1 text-sm text-neutral-500">
          Connect and verify your WhatsApp Cloud API integration. Credentials live in the server environment.
        </p>
      </div>

      {status && !configured && (
        <Alert data-testid="not-configured-alert" className="border-amber-200 bg-amber-50">
          <AlertTriangle className="h-4 w-4 text-amber-700" />
          <AlertTitle className="text-amber-900">Not configured</AlertTitle>
          <AlertDescription className="text-amber-900/90">
            {status.message}
          </AlertDescription>
        </Alert>
      )}

      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle>Connection details</CardTitle>
            <CardDescription>Non-secret configuration only. Tokens never leave the server.</CardDescription>
          </div>
          {status && <StatusBadge status={status.status} />}
        </CardHeader>
        <CardContent>
          <div className="rounded-md border border-neutral-200 bg-white px-4">
            <Row label="Phone Number ID" value={status?.phone_number_id} testid="phone-number-id" mono />
            <Row label="WhatsApp Business Account ID" value={status?.business_account_id} testid="waba-id" mono />
            <Row label="Graph API version" value={status?.graph_api_version} testid="graph-version" mono />
            <Row label="Webhook callback URL" value={status?.webhook_url} testid="webhook-url" mono />
            <Row label="Verify token configured" value={status?.verify_token_configured ? "Yes" : "No"} testid="verify-token-configured" />
            <Row label="App secret configured" value={status?.app_secret_configured ? "Yes" : "No"} testid="app-secret-configured" />
            <Row label="Last successful connection" value={status?.last_successful_connection_at || null} testid="last-connection-at" />
            <Row label="Last webhook received" value={status?.last_webhook_received_at || null} testid="last-webhook-at" />
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button
              onClick={testConnection}
              disabled={testingConn}
              variant="outline"
              data-testid="test-connection-button"
            >
              <PlugZap className="h-4 w-4" /> {testingConn ? "Testing…" : "Test connection"}
            </Button>
            <Button
              onClick={syncTemplates}
              disabled={syncing || !configured}
              variant="outline"
              data-testid="sync-templates-button"
            >
              <RefreshCcw className="h-4 w-4" /> {syncing ? "Syncing…" : "Sync templates"}
            </Button>
            <Button
              onClick={() => setRemoveConfirmOpen(true)}
              disabled={removing}
              variant="outline"
              className="ml-auto text-red-700 hover:bg-red-50"
              data-testid="remove-demo-data-button"
            >
              <Trash2 className="h-4 w-4" /> Remove demo data
            </Button>
          </div>
          {templatesSyncedAt && (
            <p className="mt-3 text-xs text-neutral-500" data-testid="templates-last-synced">
              Templates last synced at {templatesSyncedAt}. {availableTemplates.length} approved variable-free template(s).
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Send test message</CardTitle>
          <CardDescription>Verify your integration by sending a real message via the Meta API.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="space-y-2">
            <Label htmlFor="recipient">Recipient WhatsApp number (with country code)</Label>
            <Input
              id="recipient"
              placeholder="15551234567"
              value={recipient}
              onChange={(e) => setRecipient(e.target.value)}
              data-testid="test-recipient-input"
            />
          </div>

          <div className="space-y-2">
            <Label>Message type</Label>
            <RadioGroup
              value={messageType}
              onValueChange={setMessageType}
              className="flex gap-6"
              data-testid="test-message-type"
            >
              <div className="flex items-center gap-2">
                <RadioGroupItem value="template" id="mt-template" data-testid="test-type-template" />
                <Label htmlFor="mt-template" className="font-normal">Approved template</Label>
              </div>
              <div className="flex items-center gap-2">
                <RadioGroupItem value="text" id="mt-text" data-testid="test-type-text" />
                <Label htmlFor="mt-text" className="font-normal">Session text</Label>
              </div>
            </RadioGroup>
          </div>

          {messageType === "template" ? (
            <div className="space-y-2">
              <Label>Template</Label>
              <Select
                value={templateKey}
                onValueChange={setTemplateKey}
                disabled={availableTemplates.length === 0}
              >
                <SelectTrigger data-testid="test-template-select">
                  <SelectValue placeholder={availableTemplates.length ? "Select a template" : "No approved templates — sync first"} />
                </SelectTrigger>
                <SelectContent>
                  {availableTemplates.map((t) => (
                    <SelectItem key={`${t.name}::${t.language}`} value={`${t.name}::${t.language}`}>
                      {t.name} ({t.language})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          ) : (
            <div className="space-y-2">
              <Label htmlFor="text">Message text</Label>
              <Textarea
                id="text"
                rows={4}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Hi from Wappy!"
                data-testid="test-text-input"
              />
              <Alert className="border-amber-200 bg-amber-50">
                <AlertTriangle className="h-4 w-4 text-amber-700" />
                <AlertDescription className="text-amber-900/90 text-sm">
                  Ordinary text messages can only be sent within an open 24-hour customer-service window.
                </AlertDescription>
              </Alert>
            </div>
          )}

          <Button
            onClick={sendTest}
            disabled={sending || !configured || !recipient || (messageType === "template" ? !templateKey : !text.trim())}
            className="bg-emerald-600 hover:bg-emerald-700"
            data-testid="send-test-message-button"
          >
            <Send className="h-4 w-4" /> {sending ? "Sending…" : "Send test message"}
          </Button>
        </CardContent>
      </Card>

      <AlertDialog open={removeConfirmOpen} onOpenChange={setRemoveConfirmOpen}>
        <AlertDialogContent data-testid="remove-demo-confirm-dialog">
          <AlertDialogHeader>
            <AlertDialogTitle>Remove all demo data?</AlertDialogTitle>
            <AlertDialogDescription>
              This permanently deletes the seeded DEMO contacts, their conversations and messages. Your real workspace data is not affected. This cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel data-testid="remove-demo-cancel-button">Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={removeDemo}
              disabled={removing}
              className="bg-red-600 hover:bg-red-700"
              data-testid="remove-demo-confirm-button"
            >
              {removing ? "Removing…" : "Remove demo data"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
