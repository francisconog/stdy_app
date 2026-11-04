import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useLogout, useMe } from "../api/hooks";
import { useLang } from "../lib/lang";
import { homeSection, SECTIONS, useAvailableSections } from "../lib/sections";
import { ThemeToggle } from "../lib/theme";

/** Renders its child routes only for a logged-in user; otherwise redirects to /login (and back afterwards). */
export function RequireAuth() {
  const { data: me, isPending, isError } = useMe();
  const location = useLocation();
  if (isPending) return <p className="center muted">Loading…</p>;
  if (isError) return <p className="center error">Can't reach the server. Is Django running?</p>;
  if (!me) return <Navigate to="/login" replace state={{ from: location }} />;
  return <Outlet />;
}

/** "/": the section used last, or the only one the user has. */
export function Home() {
  const available = useAvailableSections();
  if (!available) return <p className="muted">Loading…</p>;
  const section = homeSection(available);
  if (!section)
    return (
      <div className="card empty">
        <p>
          <strong>Nothing to study yet.</strong> Once you're given access to a deck or an exam, it shows up here.
        </p>
      </div>
    );
  return <Navigate to={SECTIONS[section].path} replace />;
}

export function Layout() {
  const { data: me } = useMe();
  const sections = useAvailableSections() ?? [];
  const logout = useLogout();
  const navigate = useNavigate();
  const { lang, setLang } = useLang();
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand">
          stdy
        </Link>
        <nav>
          {sections.map((s) => (
            <NavLink key={s} to={SECTIONS[s].path}>
              {SECTIONS[s].label}
            </NavLink>
          ))}
        </nav>
        <div className="spacer" />
        <ThemeToggle />
        <div className="segmented" role="group" aria-label="Subject names language">
          {(["en", "pt"] as const).map((l) => (
            <button key={l} className={l === lang ? "active" : ""} onClick={() => setLang(l)}>
              {l.toUpperCase()}
            </button>
          ))}
        </div>
        <span className="muted">{me?.username}</span>
        <button className="link" onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/login") })}>
          Log out
        </button>
      </header>
      <main>
        <Outlet />
      </main>
    </div>
  );
}
