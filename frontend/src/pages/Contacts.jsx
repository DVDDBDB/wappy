import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Plus, Search, Upload, Download, Pencil, Trash2 } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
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
import api, { API_BASE } from "@/lib/api";
import { formatApiError } from "@/lib/formatError";

const emptyForm = {
  name: "",
  whatsapp_number: "",
  email: "",
  tags: "",
  opt_in_status: "inactive",
  opt_in_source: "",
  notes: "",
};

function toFormValues(c) {
  return {
    name: c.name || "",
    whatsapp_number: c.whatsapp_number || "",
    email: c.email || "",
    tags: (c.tags || []).join(", "),
    opt_in_status: c.opt_in_status || "inactive",
    opt_in_source: c.opt_in_source || "",
    notes: c.notes || "",
  };
}

function toPayload(form) {
  return {
    name: form.name.trim(),
    whatsapp_number: form.whatsapp_number.trim(),
    email: form.email.trim() || null,
    tags: form.tags
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean),
    opt_in_status: form.opt_in_status,
    opt_in_source: form.opt_in_source.trim() || null,
    notes: form.notes.trim() || null,
  };
}

export default function Contacts() {
  const [contacts, setContacts] = useState([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState(null); // contact or null
  const [form, setForm] = useState(emptyForm);
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [importResult, setImportResult] = useState(null);
  const fileRef = useRef(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await api.get("/contacts", { params: search ? { search } : {} });
      setContacts(data.contacts || []);
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    load();
  }, [load]);

  const openAdd = () => {
    setEditing(null);
    setForm(emptyForm);
    setDialogOpen(true);
  };

  const openEdit = (c) => {
    setEditing(c);
    setForm(toFormValues(c));
    setDialogOpen(true);
  };

  const save = async () => {
    setSaving(true);
    try {
      const payload = toPayload(form);
      if (editing) {
        await api.put(`/contacts/${editing.id}`, payload);
        toast.success("Contact updated");
      } else {
        await api.post("/contacts", payload);
        toast.success("Contact added");
      }
      setDialogOpen(false);
      await load();
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    try {
      await api.delete(`/contacts/${deleteTarget.id}`);
      toast.success("Contact deleted");
      setDeleteTarget(null);
      await load();
    } catch (err) {
      toast.error(formatApiError(err));
    }
  };

  const doImport = async (file) => {
    const fd = new FormData();
    fd.append("file", file);
    try {
      const { data } = await api.post("/contacts/import", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setImportResult(data);
      toast.success(`Imported — ${data.added} added, ${data.skipped} skipped, ${data.invalid.length} invalid.`);
      await load();
    } catch (err) {
      toast.error(formatApiError(err));
    }
  };

  const doExport = async () => {
    try {
      const resp = await api.get("/contacts/export", { responseType: "blob" });
      const blob = new Blob([resp.data], { type: "text/csv" });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "contacts.csv";
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      toast.error(formatApiError(err));
    }
  };

  return (
    <div className="space-y-6" data-testid="contacts-page">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Contacts</h1>
          <p className="mt-1 text-sm text-neutral-500">Manage your WhatsApp audience, opt-in status and tags.</p>
        </div>
        <div className="flex gap-2">
          <input
            ref={fileRef}
            type="file"
            accept=".csv"
            className="hidden"
            data-testid="import-file-input"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) {
                doImport(f);
                e.target.value = "";
              }
            }}
          />
          <Button variant="outline" onClick={() => fileRef.current?.click()} data-testid="import-csv-button">
            <Upload className="h-4 w-4" /> Import CSV
          </Button>
          <Button variant="outline" onClick={doExport} data-testid="export-csv-button">
            <Download className="h-4 w-4" /> Export CSV
          </Button>
          <Button onClick={openAdd} className="bg-emerald-600 hover:bg-emerald-700" data-testid="add-contact-button">
            <Plus className="h-4 w-4" /> Add contact
          </Button>
        </div>
      </div>

      {importResult && importResult.invalid?.length > 0 && (
        <div className="rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900" data-testid="import-result-summary">
          <p className="font-medium">Import complete — {importResult.added} added, {importResult.skipped} skipped, {importResult.invalid.length} invalid.</p>
          <ul className="mt-2 list-inside list-disc text-xs">
            {importResult.invalid.slice(0, 5).map((row, i) => (
              <li key={i}>Row {row.row}: {row.reason}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="relative max-w-sm">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-400" />
        <Input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by name, number or email"
          className="pl-9"
          data-testid="contacts-search-input"
        />
      </div>

      <div className="rounded-md border border-neutral-200 bg-white">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>WhatsApp number</TableHead>
              <TableHead>Email</TableHead>
              <TableHead>Tags</TableHead>
              <TableHead>Opt-in</TableHead>
              <TableHead>Last message</TableHead>
              <TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading && (
              <TableRow>
                <TableCell colSpan={7} className="py-8 text-center text-sm text-neutral-500">
                  Loading…
                </TableCell>
              </TableRow>
            )}
            {!loading && contacts.length === 0 && (
              <TableRow>
                <TableCell colSpan={7} className="py-8 text-center text-sm text-neutral-500" data-testid="contacts-empty">
                  No contacts yet. Add one or import a CSV.
                </TableCell>
              </TableRow>
            )}
            {contacts.map((c) => (
              <TableRow key={c.id} data-testid={`contact-row-${c.id}`}>
                <TableCell>
                  <div className="flex items-center gap-2">
                    <span className="font-medium">{c.name}</span>
                    {c.is_demo && (
                      <Badge className="border-neutral-200 bg-neutral-100 text-neutral-600" variant="outline">
                        demo
                      </Badge>
                    )}
                  </div>
                </TableCell>
                <TableCell className="font-mono text-xs">{c.whatsapp_number}</TableCell>
                <TableCell className="text-sm text-neutral-600">{c.email || "—"}</TableCell>
                <TableCell>
                  <div className="flex flex-wrap gap-1">
                    {(c.tags || []).map((t) => (
                      <Badge key={t} variant="outline" className="text-[11px]">
                        {t}
                      </Badge>
                    ))}
                  </div>
                </TableCell>
                <TableCell>
                  <Badge
                    className={
                      c.opt_in_status === "active"
                        ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                        : c.opt_in_status === "unsubscribed"
                        ? "border-red-200 bg-red-50 text-red-800"
                        : "border-neutral-200 bg-neutral-100 text-neutral-700"
                    }
                    variant="outline"
                  >
                    {c.opt_in_status}
                  </Badge>
                </TableCell>
                <TableCell className="text-sm text-neutral-600">
                  {c.last_message_at ? new Date(c.last_message_at).toLocaleString() : "—"}
                </TableCell>
                <TableCell className="text-right">
                  <Button
                    size="icon"
                    variant="ghost"
                    onClick={() => openEdit(c)}
                    data-testid={`edit-contact-${c.id}`}
                  >
                    <Pencil className="h-4 w-4" />
                  </Button>
                  <Button
                    size="icon"
                    variant="ghost"
                    onClick={() => setDeleteTarget(c)}
                    className="text-red-600 hover:text-red-700"
                    data-testid={`delete-contact-${c.id}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="sm:max-w-lg" data-testid="contact-dialog">
          <DialogHeader>
            <DialogTitle>{editing ? "Edit contact" : "Add contact"}</DialogTitle>
            <DialogDescription>All contacts live inside your workspace.</DialogDescription>
          </DialogHeader>
          <div className="grid gap-4 py-2">
            <div className="grid gap-2">
              <Label htmlFor="name">Name</Label>
              <Input id="name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} data-testid="contact-name-input" />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="number">WhatsApp number</Label>
              <Input
                id="number"
                placeholder="+1 555 123 4567"
                value={form.whatsapp_number}
                onChange={(e) => setForm({ ...form, whatsapp_number: e.target.value })}
                data-testid="contact-number-input"
              />
              <p className="text-xs text-neutral-500">Country code required. Spaces, dashes and + are auto-stripped.</p>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="grid gap-2">
                <Label htmlFor="email">Email</Label>
                <Input id="email" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} data-testid="contact-email-input" />
              </div>
              <div className="grid gap-2">
                <Label htmlFor="optin">Opt-in status</Label>
                <Select value={form.opt_in_status} onValueChange={(v) => setForm({ ...form, opt_in_status: v })}>
                  <SelectTrigger data-testid="contact-optin-select"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="inactive">Inactive</SelectItem>
                    <SelectItem value="active">Active</SelectItem>
                    <SelectItem value="unsubscribed">Unsubscribed</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="tags">Tags (comma separated)</Label>
              <Input id="tags" value={form.tags} onChange={(e) => setForm({ ...form, tags: e.target.value })} data-testid="contact-tags-input" />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="optsrc">Opt-in source</Label>
              <Input id="optsrc" value={form.opt_in_source} onChange={(e) => setForm({ ...form, opt_in_source: e.target.value })} data-testid="contact-optsource-input" />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="notes">Notes</Label>
              <Textarea id="notes" rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} data-testid="contact-notes-input" />
            </div>
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDialogOpen(false)} data-testid="contact-cancel-button">Cancel</Button>
            <Button onClick={save} disabled={saving || !form.name.trim() || !form.whatsapp_number.trim()} className="bg-emerald-600 hover:bg-emerald-700" data-testid="contact-save-button">
              {saving ? "Saving…" : editing ? "Save changes" : "Add contact"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog open={!!deleteTarget} onOpenChange={(v) => !v && setDeleteTarget(null)}>
        <AlertDialogContent data-testid="delete-contact-dialog">
          <AlertDialogHeader>
            <AlertDialogTitle>Delete contact?</AlertDialogTitle>
            <AlertDialogDescription>
              This removes {deleteTarget?.name} and their conversation history. This cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel data-testid="delete-cancel-button">Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={confirmDelete} className="bg-red-600 hover:bg-red-700" data-testid="delete-confirm-button">
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
