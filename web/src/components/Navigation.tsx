import { Link, useLocation } from "react-router";
import "./Navigation.css";

/** The main pages, and where the pages that belong to them are. */
const PAGES = [
  { to: "/", name: "Campaigns", below: "/campaigns/" },
  { to: "/audiences", name: "Audiences", below: "/audiences/" },
  { to: "/brands", name: "Brands", below: "/brands/" },
  { to: "/runs", name: "Runs", below: "/runs/" },
  { to: "/settings", name: "Settings", below: "/webhook" },
];

export function Navigation() {
  const { pathname } = useLocation();
  return (
    <nav className="pages" aria-label="Main">
      {PAGES.map(({ to, name, below }) => (
        <Link
          key={to}
          to={to}
          aria-current={pathname === to ? "page" : pathname.startsWith(below) ? "true" : undefined}
        >
          {name}
        </Link>
      ))}
    </nav>
  );
}
