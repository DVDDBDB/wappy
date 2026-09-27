import { NavLink, useNavigate } from "react-router-dom";
import {
  LayoutDashboard,
  MessageSquare,
  Users,
  FileText,
  Megaphone,
  Settings as SettingsIcon,
  Bot,
  UsersRound,
  CreditCard,
  LogOut,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";

const enabledItems = [
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard, testid: "nav-dashboard" },
  { to: "/inbox", label: "Inbox", icon: MessageSquare, testid: "nav-inbox" },
  { to: "/contacts", label: "Contacts", icon: Users, testid: "nav-contacts" },
  { to: "/templates", label: "Templates", icon: FileText, testid: "nav-templates" },
  { to: "/campaigns", label: "Campaigns", icon: Megaphone, testid: "nav-campaigns" },
  { to: "/settings", label: "Settings", icon: SettingsIcon, testid: "nav-settings" },
];

const disabledItems = [
  { label: "AI & Automation", icon: Bot, testid: "nav-ai-disabled" },
  { label: "Team", icon: UsersRound, testid: "nav-team-disabled" },
  { label: "Billing", icon: CreditCard, testid: "nav-billing-disabled" },
];

export default function AppLayout({ children }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="flex min-h-screen bg-neutral-50 text-neutral-900">
      <aside
        className="flex w-64 flex-col border-r border-neutral-200 bg-white"
        data-testid="app-sidebar"
      >
        <div className="flex h-16 items-center gap-2 border-b border-neutral-200 px-6">
          <div className="flex h-8 w-8 items-center justify-center rounded-md bg-emerald-600 text-white text-sm font-semibold">
            W
          </div>
          <span className="font-semibold tracking-tight">Wappy</span>
        </div>
        <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-6">
          <div>
            <p className="px-3 text-xs font-medium uppercase tracking-wider text-neutral-400">
              Workspace
            </p>
            <ul className="mt-2 space-y-1">
              {enabledItems.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    data-testid={item.testid}
                    className={({ isActive }) =>
                      `flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors ${
                        isActive
                          ? "bg-emerald-50 text-emerald-700 font-medium"
                          : "text-neutral-700 hover:bg-neutral-100"
                      }`
                    }
                  >
                    <item.icon className="h-4 w-4" />
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <p className="px-3 text-xs font-medium uppercase tracking-wider text-neutral-400">
              Coming Later
            </p>
            <ul className="mt-2 space-y-1">
              {disabledItems.map((item) => (
                <li key={item.label}>
                  <div
                    data-testid={item.testid}
                    className="flex items-center justify-between rounded-md px-3 py-2 text-sm text-neutral-400 cursor-not-allowed"
                    aria-disabled="true"
                    title="Coming Later"
                  >
                    <span className="flex items-center gap-3">
                      <item.icon className="h-4 w-4" />
                      {item.label}
                    </span>
                    <span className="rounded-full border border-neutral-200 bg-neutral-50 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-neutral-500">
                      Soon
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </nav>
        <div className="border-t border-neutral-200 p-3">
          <div className="flex items-center justify-between rounded-md px-3 py-2">
            <div className="min-w-0">
              <p className="truncate text-sm font-medium" data-testid="current-user-name">
                {user?.name || "—"}
              </p>
              <p className="truncate text-xs text-neutral-500" data-testid="current-user-email">
                {user?.email}
              </p>
            </div>
            <Button
              variant="ghost"
              size="icon"
              onClick={handleLogout}
              data-testid="logout-button"
              title="Log out"
            >
              <LogOut className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </aside>
      <main className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-6xl p-8">{children}</div>
      </main>
    </div>
  );
}
