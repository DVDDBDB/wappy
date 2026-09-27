import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { formatDistanceToNow } from "date-fns";
import {
  Check,
  CheckCheck,
  AlertTriangle,
  Send,
  Search,
  MessageSquare,
} from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import api from "@/lib/api";
import { formatApiError } from "@/lib/formatError";

const LIST_POLL_MS = 15000;
const THREAD_POLL_MS = 10000;

function fmtRel(iso) {
  if (!iso) return "";
  try {
    return formatDistanceToNow(new Date(iso), { addSuffix: true });
  } catch (_e) {
    return "";
  }
}

function StatusTicks({ status, errorMessage }) {
  if (status === "failed") {
    return (
      <span
        className="inline-flex items-center gap-1 text-red-600"
        title={errorMessage || "Send failed"}
        data-testid="msg-status-failed"
      >
        <AlertTriangle className="h-3 w-3" />
      </span>
    );
  }
  if (status === "read") {
    return (
      <span className="text-sky-500" title="Read" data-testid="msg-status-read">
        <CheckCheck className="h-3 w-3" />
      </span>
    );
  }
  if (status === "delivered") {
    return (
      <span className="text-neutral-400" title="Delivered" data-testid="msg-status-delivered">
        <CheckCheck className="h-3 w-3" />
      </span>
    );
  }
  return (
    <span className="text-neutral-400" title="Sent" data-testid="msg-status-sent">
      <Check className="h-3 w-3" />
    </span>
  );
}

function MessageBubble({ m }) {
  const outgoing = m.direction === "outbound";
  const bubbleCls = outgoing
    ? "bg-emerald-600 text-white"
    : "bg-white text-neutral-900 border border-neutral-200";
  return (
    <div className={`flex ${outgoing ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[70%] rounded-2xl px-4 py-2 ${bubbleCls} shadow-sm`} data-testid={`msg-${outgoing ? "out" : "in"}`}>
        <p className="whitespace-pre-wrap text-sm">{m.text}</p>
        <div className={`mt-1 flex items-center gap-2 text-[10px] ${outgoing ? "text-emerald-50/90" : "text-neutral-500"}`}>
          <span>{fmtRel(m.timestamp)}</span>
          {outgoing && <StatusTicks status={m.status} errorMessage={m.error_message} />}
        </div>
      </div>
    </div>
  );
}

export default function Inbox() {
  const [conversations, setConversations] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [thread, setThread] = useState(null);
  const [search, setSearch] = useState("");
  const [text, setText] = useState("");
  const [templateKey, setTemplateKey] = useState("");
  const [templates, setTemplates] = useState([]);
  const [sending, setSending] = useState(false);
  const scrollRef = useRef(null);
  const listReqIdRef = useRef(0);
  const activeSearchRef = useRef("");

  useEffect(() => {
    activeSearchRef.current = search;
  }, [search]);

  const loadConversations = useCallback(async (opts = {}) => {
    const term = opts.searchOverride !== undefined ? opts.searchOverride : activeSearchRef.current;
    const reqId = ++listReqIdRef.current;
    try {
      const { data } = await api.get("/conversations", { params: term ? { search: term } : {} });
      // Ignore stale responses whose search term no longer matches the active one
      if (reqId !== listReqIdRef.current) return;
      if (term !== activeSearchRef.current) return;
      setConversations(data.conversations || []);
    } catch (err) {
      // Silent, avoid toast spam during polling
      console.warn("loadConversations failed", err);
    }
  }, []);

  const loadThread = useCallback(async (conversationId) => {
    if (!conversationId) return;
    try {
      const { data } = await api.get(`/conversations/${conversationId}/messages`);
      setThread(data);
    } catch (err) {
      toast.error(formatApiError(err));
    }
  }, []);

  const loadTemplates = useCallback(async () => {
    try {
      const { data } = await api.get("/settings/whatsapp/templates");
      setTemplates((data.templates || []).filter((t) => t.status === "APPROVED" && !t.has_variables));
    } catch (_e) {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    loadConversations();
    loadTemplates();
  }, [loadConversations, loadTemplates]);

  // Debounced refetch on search change (skips race with the 15s polling interval)
  useEffect(() => {
    const t = setTimeout(() => loadConversations({ searchOverride: search }), 200);
    return () => clearTimeout(t);
  }, [search, loadConversations]);

  useEffect(() => {
    const t = setInterval(() => loadConversations(), LIST_POLL_MS);
    return () => clearInterval(t);
  }, [loadConversations]);

  useEffect(() => {
    if (!selectedId) return;
    loadThread(selectedId);
    const t = setInterval(() => loadThread(selectedId), THREAD_POLL_MS);
    return () => clearInterval(t);
  }, [selectedId, loadThread]);

  // Auto-scroll to bottom when messages change
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [thread?.messages?.length]);

  const openConversation = async (cv) => {
    setSelectedId(cv.id);
    setText("");
    setTemplateKey("");
    try {
      await api.post(`/conversations/${cv.id}/mark-read`);
      setConversations((prev) => prev.map((c) => (c.id === cv.id ? { ...c, unread_count: 0 } : c)));
    } catch (_e) {
      /* ignore */
    }
  };

  const windowOpen = thread?.conversation?.service_window_open;

  const canSendText = windowOpen && text.trim().length > 0;
  const canSendTemplate = !!templateKey;

  const send = async () => {
    if (!thread) return;
    const conversationId = thread.conversation.id;
    setSending(true);
    try {
      let body;
      if (windowOpen) {
        body = { text: text.trim() };
      } else {
        const [name, language] = (templateKey || "").split("::");
        body = { template_name: name, template_language: language };
      }
      const { data } = await api.post(`/conversations/${conversationId}/send`, body);
      if (data.ok) {
        toast.success("Message sent");
      } else {
        toast.error(data.message || "Send failed");
      }
      setText("");
      setTemplateKey("");
      await loadThread(conversationId);
      await loadConversations();
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setSending(false);
    }
  };

  const filtered = useMemo(() => conversations, [conversations]);

  return (
    <div className="-m-8 flex h-[calc(100vh-0px)] flex-col" data-testid="inbox-page">
      <div className="border-b border-neutral-200 bg-white px-8 py-4">
        <h1 className="text-2xl font-semibold tracking-tight">Inbox</h1>
        <p className="text-sm text-neutral-500">Live WhatsApp conversations for your workspace.</p>
      </div>
      <div className="flex flex-1 overflow-hidden">
        {/* Left column */}
        <div className="flex w-96 flex-col border-r border-neutral-200 bg-white" data-testid="conversation-list">
          <div className="border-b border-neutral-200 p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-400" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by name or number"
                className="pl-9"
                data-testid="conversation-search-input"
              />
            </div>
          </div>
          <div className="flex-1 overflow-y-auto">
            {filtered.length === 0 && (
              <div className="p-8 text-center text-sm text-neutral-500" data-testid="no-conversations-empty">
                No conversations yet.
              </div>
            )}
            {filtered.map((cv) => (
              <button
                key={cv.id}
                onClick={() => openConversation(cv)}
                data-testid={`conversation-item-${cv.id}`}
                className={`flex w-full items-start gap-3 border-b border-neutral-100 px-4 py-3 text-left transition-colors hover:bg-neutral-50 ${
                  selectedId === cv.id ? "bg-emerald-50" : ""
                }`}
              >
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-neutral-100 text-neutral-600 font-medium">
                  {(cv.contact?.name || cv.contact?.whatsapp_number || "?").slice(0, 1).toUpperCase()}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-medium text-neutral-900" data-testid={`conversation-name-${cv.id}`}>
                      {cv.contact?.name || cv.contact?.whatsapp_number}
                    </span>
                    <span className="shrink-0 text-[11px] text-neutral-500">{fmtRel(cv.last_message_at)}</span>
                  </div>
                  <div className="mt-0.5 truncate font-mono text-[11px] text-neutral-500" data-testid={`conversation-number-${cv.id}`}>
                    {cv.contact?.whatsapp_number}
                  </div>
                  <div className="mt-1 flex items-center justify-between gap-2">
                    <span className="truncate text-xs text-neutral-500">
                      {cv.last_message?.text || " "}
                    </span>
                    {cv.unread_count > 0 && (
                      <Badge className="bg-emerald-600 text-white" data-testid={`unread-${cv.id}`}>
                        {cv.unread_count}
                      </Badge>
                    )}
                  </div>
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* Right column */}
        <div className="flex flex-1 flex-col bg-neutral-50">
          {!thread ? (
            <div className="flex flex-1 items-center justify-center text-neutral-400" data-testid="no-thread-selected">
              <div className="flex flex-col items-center gap-2">
                <MessageSquare className="h-8 w-8" />
                <p className="text-sm">Select a conversation to view messages</p>
              </div>
            </div>
          ) : (
            <>
              <div className="border-b border-neutral-200 bg-white px-6 py-3" data-testid="thread-header">
                <p className="font-medium text-neutral-900">
                  {thread.conversation.contact?.name || thread.conversation.contact?.whatsapp_number}
                </p>
                <p className="text-xs text-neutral-500 font-mono">
                  {thread.conversation.contact?.whatsapp_number}
                </p>
              </div>
              <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto px-6 py-4" data-testid="thread-messages">
                {(thread.messages || []).length === 0 && (
                  <p className="text-center text-sm text-neutral-400">No messages yet.</p>
                )}
                {thread.messages.map((m) => (
                  <MessageBubble key={m.id} m={m} />
                ))}
              </div>
              <div className="border-t border-neutral-200 bg-white p-4" data-testid="composer">
                {windowOpen ? (
                  <div className="flex items-end gap-2">
                    <Textarea
                      value={text}
                      onChange={(e) => setText(e.target.value)}
                      rows={2}
                      placeholder="Type a message… (Enter to send, Shift+Enter for newline)"
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.shiftKey) {
                          e.preventDefault();
                          if (canSendText && !sending) send();
                        }
                      }}
                      data-testid="composer-text-input"
                    />
                    <Button
                      onClick={send}
                      disabled={!canSendText || sending}
                      className="bg-emerald-600 hover:bg-emerald-700"
                      data-testid="composer-send-button"
                    >
                      <Send className="h-4 w-4" /> {sending ? "Sending…" : "Send"}
                    </Button>
                  </div>
                ) : (
                  <div className="space-y-3">
                    <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" data-testid="window-closed-notice">
                      The 24-hour service window has closed.
                    </p>
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
                      <div className="flex-1">
                        <label className="mb-1 block text-xs text-neutral-500">Reply with an approved template</label>
                        <Select
                          value={templateKey}
                          onValueChange={setTemplateKey}
                          disabled={templates.length === 0}
                        >
                          <SelectTrigger data-testid="composer-template-select">
                            <SelectValue placeholder={templates.length ? "Select a template" : "No approved templates — sync in Settings"} />
                          </SelectTrigger>
                          <SelectContent>
                            {templates.map((t) => (
                              <SelectItem key={`${t.name}::${t.language}`} value={`${t.name}::${t.language}`}>
                                {t.name} ({t.language})
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                      <Button
                        onClick={send}
                        disabled={!canSendTemplate || sending}
                        className="bg-emerald-600 hover:bg-emerald-700"
                        data-testid="composer-send-template-button"
                      >
                        <Send className="h-4 w-4" /> {sending ? "Sending…" : "Send template"}
                      </Button>
                    </div>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
