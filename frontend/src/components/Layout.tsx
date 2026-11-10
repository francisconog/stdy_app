import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useLogout, useMe, useSyncTimeZone } from "../api/hooks";
import { LangToggle, useT } from "../lib/lang";
import { SECTIONS, useAvailableSections } from "../lib/sections";
import { ThemeToggle } from "../lib/theme";

/** Renders its child routes only for a logged-in user; otherwise redirects to /login (and back afterwards). */
export function RequireAuth() {
  const { data: me, isPending, isError } = useMe();
  const location = useLocation();
  const t = useT();
  if (isPending) return <p className="center muted">{t.common.loading}</p>;
  if (isError) return <p className="center error">{t.common.serverDown}</p>;
  if (!me) return <Navigate to="/login" replace state={{ from: location }} />;
  return <Outlet />;
}

export function Layout() {
  const { data: me } = useMe();
  const sections = useAvailableSections() ?? [];
  const logout = useLogout();
  const navigate = useNavigate();
  const t = useT();
  useSyncTimeZone(!!me);
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand">
          stdy
        </Link>
        <nav>
          <NavLink to="/" end>
            {t.nav.home}
          </NavLink>
          {sections.map((s) => (
            <NavLink key={s} to={SECTIONS[s].path}>
              {t.nav[SECTIONS[s].label]}
            </NavLink>
          ))}
          {(me?.role === "owner" || me?.role === "admin") && <NavLink to="/teaching">{t.nav.teaching}</NavLink>}
        </nav>
        <div className="spacer" />
        <ThemeToggle />
        <LangToggle />
        <NavLink to="/account" className="account-link" title={t.nav.account}>
          {me?.display_name ?? me?.username}
        </NavLink>
        <button className="link" onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/login") })}>
          {t.nav.logout}
        </button>
      </header>
      <main>
        <Outlet />
      </main>
    </div>
  );
}
