import classnames from "classnames";
import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import NextLink from "next/link";

import {
  useSpecialKeyShortcuts,
  getMetaKeyLabel,
  ShortcutConfig,
  GO_PROJECTS_SHORTCUT,
  GO_EXPORT_SHORTCUT,
  getSpecialKeyLabel,
} from "@/utils/keyboard";
import { SONARI_WIKI_URL } from "@/constants";
import { getEcohubUrl } from "@/utils/ecohub";
import UserContext from "@/app/(base)/context";
import { useAuth } from "@/components/auth/AuthContext";
import useAppTheme from "@/hooks/useAppTheme";

import KeyboardKey from "../KeyboardKey";
import {
  AnnotationProjectIcon,
  SonariIcon,
  DownloadIcon,
  TagIcon,
  UserIcon,
  DocsIcon,
  BackToEcohubIcon,
  ExternalLinkIcon,
  PinIcon,
  UnpinIcon,
  SidebarExpandIcon,
  SidebarCollapseIcon,
  ChevronUpIcon,
  SettingsIcon,
  SunIcon,
  MoonIcon,
  LogOutIcon,
} from "@/components/icons";
import Tooltip from "@/components/Tooltip";

import type { ReactNode } from "react";

const PINNED_KEY = "sonari-sidebar-pinned";

function readPinned(): boolean {
  try {
    return localStorage.getItem(PINNED_KEY) === "1";
  } catch {
    return false;
  }
}

function writePinned(pinned: boolean) {
  try {
    localStorage.setItem(PINNED_KEY, pinned ? "1" : "0");
  } catch {
    /* storage unavailable: the choice lasts for this page only */
  }
}

/** Tooltip to the right of a sidebar item; skipped when there is nothing to say. */
function SidebarTooltip({
  tip,
  keyboardKeys,
  children,
}: {
  tip: string | null;
  keyboardKeys?: string[];
  children: ReactNode;
}) {
  if (tip == null) return <>{children}</>;
  return (
    <Tooltip
      portal={true}
      fullWidth={true}
      tooltip={
        <p className="whitespace-nowrap text-ink-700 dark:text-ink-300">
          {tip}
          {keyboardKeys != null && (
            <span className="pl-2">
              {keyboardKeys.map((keyboardKey) => (
                <KeyboardKey key={`key${keyboardKey}`} code={keyboardKey} />
              ))}
            </span>
          )}
        </p>
      }
    >
      {children}
    </Tooltip>
  );
}

type NavItem = {
  id: string;
  label: string;
  href: string;
  icon: ReactNode;
  isActive?: boolean;
  external?: boolean;
  keyboardKeys?: string[];
};

/**
 * One item on the slate-green sidebar, as ecohub's SidebarNavItem: icon and label, only the
 * icon when collapsed (its label then moves to the tooltip).
 */
function SidebarNavItem({ item, collapsed }: { item: NavItem; collapsed: boolean }) {
  const className = classnames(
    "sidebar-item",
    item.isActive && "sidebar-item--active",
    collapsed && "justify-center",
  );
  const body = (
    <>
      <span className="flex shrink-0" aria-hidden="true">
        {item.icon}
      </span>
      <span className={collapsed ? "sr-only" : "min-w-0 flex-1 truncate"}>{item.label}</span>
      {item.external && (
        <>
          {!collapsed && <ExternalLinkIcon className="h-4 w-4 shrink-0" aria-hidden="true" />}
          <span className="sr-only">(opens in a new tab)</span>
        </>
      )}
    </>
  );
  // Expanded, the label is visible: the tooltip then only carries the shortcut, if any.
  const tip = collapsed || item.keyboardKeys != null ? item.label : null;
  return (
    <SidebarTooltip tip={tip} keyboardKeys={item.keyboardKeys}>
      {item.external ? (
        <a href={item.href} target="_blank" rel="noopener noreferrer" className={className}>
          {body}
        </a>
      ) : (
        <NextLink
          href={item.href}
          className={className}
          aria-current={item.isActive ? "page" : undefined}
        >
          {body}
        </NextLink>
      )}
    </SidebarTooltip>
  );
}

/**
 * Light or dark, right in the sidebar. The choice is shared with EcoHub (hooks/useAppTheme.ts).
 */
function ThemeSwitch({ collapsed }: { collapsed: boolean }) {
  const { theme, toggleTheme } = useAppTheme();
  const dark = theme === "dark";
  return (
    <SidebarTooltip tip={collapsed ? (dark ? "Dark mode: on" : "Dark mode: off") : null}>
      <button
        type="button"
        role="switch"
        aria-checked={dark}
        className={classnames("sidebar-item", collapsed && "justify-center")}
        data-testid="sidebar-theme-switch"
        onClick={toggleTheme}
      >
        {dark ? (
          <MoonIcon className="h-5 w-5 shrink-0" aria-hidden="true" />
        ) : (
          <SunIcon className="h-5 w-5 shrink-0" aria-hidden="true" />
        )}
        <span className={collapsed ? "sr-only" : "min-w-0 flex-1 truncate"}>Dark mode</span>
        {!collapsed && (
          <span
            className={classnames("sidebar-switch", dark && "sidebar-switch--on")}
            aria-hidden="true"
          />
        )}
      </button>
    </SidebarTooltip>
  );
}

const MENU_ITEM =
  "flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-surface-subtle focus-visible:bg-surface-subtle";

/**
 * Account menu, as ecohub's sidebar user menu: who is signed in, account settings, sign out.
 */
function AccountMenu({ collapsed, isActive }: { collapsed: boolean; isActive: boolean }) {
  const user = useContext(UserContext);
  const { logout } = useAuth();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const pathname = usePathname();

  useEffect(() => setOpen(false), [pathname, collapsed]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const displayName = user.name || user.username || "Account";

  return (
    <div ref={root} className="relative">
      <SidebarTooltip tip={collapsed && !open ? displayName : null}>
        <button
          type="button"
          className={classnames(
            "sidebar-item",
            isActive && "sidebar-item--active",
            collapsed && "justify-center",
          )}
          aria-expanded={open}
          aria-haspopup="menu"
          data-testid="sidebar-user-button"
          onClick={() => setOpen((value) => !value)}
        >
          <UserIcon className="h-5 w-5 shrink-0" aria-hidden="true" />
          <span className={collapsed ? "sr-only" : "min-w-0 flex-1 truncate"}>{displayName}</span>
          {!collapsed && (
            <ChevronUpIcon
              className={classnames(
                "h-4 w-4 shrink-0 transition-transform duration-150",
                !open && "rotate-180",
              )}
              aria-hidden="true"
            />
          )}
        </button>
      </SidebarTooltip>
      {open && (
        <div
          role="menu"
          aria-label="Account"
          data-testid="sidebar-user-menu"
          className={classnames(
            "sidebar-popover absolute z-50 w-64 rounded border border-base-300 p-2 shadow-lg",
            collapsed ? "bottom-0 left-full ml-2" : "bottom-full left-0 mb-1",
          )}
        >
          <div className="px-2 py-1 text-xs text-ink-500 dark:text-ink-400">
            <p className="truncate">{displayName}</p>
            {user.email && <p className="truncate">{user.email}</p>}
          </div>
          <NextLink href="/settings" role="menuitem" className={MENU_ITEM}>
            <SettingsIcon className="h-4 w-4" aria-hidden="true" />
            Account settings
          </NextLink>
          <button
            type="button"
            role="menuitem"
            className={classnames(MENU_ITEM, "text-error")}
            onClick={() => {
              setOpen(false);
              void logout();
            }}
          >
            <LogOutIcon className="h-4 w-4" aria-hidden="true" />
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}

export function SideMenu() {
  const pathname = usePathname() ?? "";
  const router = useRouter();
  const shortcuts: ShortcutConfig[] = useMemo(
    () => [
      {
        key: GO_PROJECTS_SHORTCUT,
        shiftKey: true,
        metaKey: true,
        action: () => {
          router.push("/annotation_projects");
        },
      },
      {
        key: GO_EXPORT_SHORTCUT,
        shiftKey: true,
        metaKey: true,
        action: () => {
          router.push("/export");
        },
      },
    ],
    [router],
  );

  useSpecialKeyShortcuts(shortcuts);

  // Collapsed until the user pins it open, as in ecohub. Read after mount: the static export
  // renders without localStorage or window.location (which the EcoHub fallback reads).
  const [pinned, setPinned] = useState(false);
  const [collapsed, setCollapsed] = useState(true);
  const [ecohubUrl, setEcohubUrl] = useState<string | null>(null);
  useEffect(() => {
    const stored = readPinned();
    setPinned(stored);
    setCollapsed(!stored);
    setEcohubUrl(getEcohubUrl());
  }, []);

  // An unpinned sidebar that was opened closes again after navigating. Reads the stored choice,
  // not the state: on mount this runs before the state from storage is in.
  useEffect(() => {
    if (!readPinned()) setCollapsed(true);
  }, [pathname]);

  const togglePinned = () => {
    const next = !pinned;
    setPinned(next);
    if (next) setCollapsed(false);
    writePinned(next);
  };

  const mainItems: NavItem[] = [
    {
      id: "projects",
      label: "Annotation projects",
      href: "/annotation_projects",
      icon: <AnnotationProjectIcon className="h-5 w-5" />,
      isActive: pathname.startsWith("/annotation_projects"),
      keyboardKeys: [getSpecialKeyLabel("Shift"), getMetaKeyLabel(), "1"],
    },
    {
      id: "export",
      label: "Export",
      href: "/export",
      icon: <DownloadIcon className="h-5 w-5" />,
      isActive: pathname.startsWith("/export"),
      keyboardKeys: [getSpecialKeyLabel("Shift"), getMetaKeyLabel(), "2"],
    },
    {
      id: "tags",
      label: "Tags",
      href: "/tags",
      icon: <TagIcon className="h-5 w-5" />,
      isActive: pathname.startsWith("/tags"),
    },
  ];

  const footerItems: NavItem[] = [
    {
      id: "docs",
      label: "Documentation",
      href: SONARI_WIKI_URL,
      icon: <DocsIcon className="h-5 w-5" />,
      external: true,
    },
  ];

  return (
    <aside
      id="side-menu"
      className={classnames(
        "app-sidebar sticky left-0 top-0 z-40 flex h-screen shrink-0 flex-col transition-[width] duration-200",
        collapsed ? "w-14" : "w-56",
      )}
      aria-label="Sidebar"
      data-testid="app-sidebar"
    >
      {/* Logo and name, then pin and collapse */}
      <div
        className={classnames(
          "flex items-center gap-1 p-2",
          collapsed ? "flex-col" : "justify-between",
        )}
      >
        <SidebarTooltip tip={collapsed ? "Sonari" : null}>
          <NextLink
            href="/"
            className={classnames(
              "flex min-w-0 items-center gap-2 rounded px-1 py-1",
              collapsed && "justify-center",
            )}
          >
            <SonariIcon width={28} height={28} className="sidebar-logo h-7 w-7 shrink-0" />
            <span
              className={collapsed ? "sr-only" : "truncate text-base font-bold leading-tight"}
            >
              Sonari
            </span>
          </NextLink>
        </SidebarTooltip>
        <div className="flex shrink-0 items-center">
          {!collapsed && (
            <button
              type="button"
              className="sidebar-icon-button"
              title={pinned ? "Unpin sidebar" : "Pin sidebar"}
              aria-label={pinned ? "Unpin sidebar" : "Pin sidebar"}
              aria-pressed={pinned}
              onClick={togglePinned}
            >
              {pinned ? (
                <UnpinIcon className="h-4 w-4" aria-hidden="true" />
              ) : (
                <PinIcon className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
          )}
          <button
            type="button"
            className="sidebar-icon-button"
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!collapsed}
            aria-controls="side-menu"
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? (
              <SidebarExpandIcon className="h-4 w-4" aria-hidden="true" />
            ) : (
              <SidebarCollapseIcon className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        </div>
      </div>

      {/* Back to EcoHub: first thing under the name, in signal-orange so it reads as the way out */}
      {ecohubUrl != null && (
        <div className="px-2 pb-2">
          <SidebarTooltip tip={collapsed ? "Back to EcoHub" : null}>
            <a
              href={ecohubUrl}
              className={classnames(
                "sidebar-item sidebar-item--ecohub",
                collapsed && "justify-center",
              )}
              data-testid="sidebar-ecohub-link"
            >
              <BackToEcohubIcon className="h-5 w-5 shrink-0" aria-hidden="true" />
              <span className={collapsed ? "sr-only" : "truncate"}>Back to EcoHub</span>
            </a>
          </SidebarTooltip>
        </div>
      )}

      <nav
        className={classnames(
          "sidebar-divider flex min-h-0 flex-1 flex-col p-2",
          collapsed ? "overflow-visible" : "overflow-y-auto",
        )}
        aria-label="Main navigation"
      >
        <ul className="space-y-1">
          {mainItems.map((item) => (
            <li key={item.id}>
              <SidebarNavItem item={item} collapsed={collapsed} />
            </li>
          ))}
        </ul>
      </nav>

      <ul className="sidebar-divider space-y-1 p-2">
        {footerItems.map((item) => (
          <li key={item.id}>
            <SidebarNavItem item={item} collapsed={collapsed} />
          </li>
        ))}
        <li>
          <ThemeSwitch collapsed={collapsed} />
        </li>
        <li>
          <AccountMenu collapsed={collapsed} isActive={pathname.startsWith("/settings")} />
        </li>
      </ul>
    </aside>
  );
}
