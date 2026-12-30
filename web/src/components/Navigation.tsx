import {
  type LucideIcon,
  Megaphone,
  Menu,
  Monitor,
  Moon,
  Play,
  Settings,
  Stamp,
  Sun,
  Users,
} from "lucide-react";
import { type ReactNode, useEffect, useRef } from "react";
import { Link, useLocation } from "react-router";
import { type Theme, useTheme } from "../lib/theme";
import "./Navigation.css";

interface Page {
  to: string;
  name: string;
  /** Where the pages that belong to it are. */
  below: string;
  icon: LucideIcon;
}

/** The main pages: the work and what it is made from, then the server that does it. */
const PAGES: Page[][] = [
  [
    { to: "/", name: "Campaigns", below: "/campaigns/", icon: Megaphone },
    { to: "/audiences", name: "Audiences", below: "/audiences/", icon: Users },
    { to: "/brands", name: "Brands", below: "/brands/", icon: Stamp },
  ],
  [
    { to: "/runs", name: "Runs", below: "/runs/", icon: Play },
    { to: "/settings", name: "Settings", below: "/deliveries", icon: Settings },
  ],
];

const MENU = "menu";

/** The column at the side. On a phone it is a line at the top, with the pages in a menu. */
export function Navigation({ account }: { account: ReactNode }) {
  const { pathname } = useLocation();
  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // The browser closes a menu for a click beside it, but not for a link in it.
    if (menu.current?.matches(":popover-open")) menu.current.hidePopover();
  }, [pathname]);
  return (
    <header className="side">
      <div className="brandline">
        <Link to="/" className="brand">
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <rect width="16" height="16" rx="3.5" />
            <path d="M5 3.5h6.5v2H7.2v1.8h3.7v2H7.2v3.2H5z" />
          </svg>
          <span className="name">Campaign Forge</span>
        </Link>
        <button type="button" className="menu-button" popoverTarget={MENU}>
          <Menu />
          Menu
        </button>
      </div>
      <div className="menu" id={MENU} ref={menu} popover="auto">
        <nav className="pages" aria-label="Main">
          {PAGES.map((group, index) => (
            <ul key={index}>
              {group.map(({ to, name, below, icon: Icon }) => (
                <li key={to}>
                  <Link
                    to={to}
                    aria-current={
                      pathname === to ? "page" : pathname.startsWith(below) ? "true" : undefined
                    }
                  >
                    <Icon />
                    <span className="name">{name}</span>
                  </Link>
                </li>
              ))}
            </ul>
          ))}
        </nav>
        <div className="foot">
          <ThemeChoice />
          {account}
        </div>
      </div>
    </header>
  );
}

const THEMES: { theme: Theme; name: string; icon: LucideIcon }[] = [
  { theme: "system", name: "Like the system", icon: Monitor },
  { theme: "light", name: "Light", icon: Sun },
  { theme: "dark", name: "Dark", icon: Moon },
];

function ThemeChoice() {
  const [chosen, choose] = useTheme();
  return (
    <fieldset className="themes">
      <legend className="hidden">Colours</legend>
      {THEMES.map(({ theme, name, icon: Icon }) => (
        <label key={theme} title={name}>
          <input
            type="radio"
            name="theme"
            className="hidden"
            checked={chosen === theme}
            onChange={() => choose(theme)}
          />
          <Icon />
          <span className="hidden">{name}</span>
        </label>
      ))}
    </fieldset>
  );
}
