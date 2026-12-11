import { BookOpen, GraduationCap, House } from "lucide-react";
import { useEffect } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation } from "react-router";
import { useBrand, useEnvironment, useMaterials, useMe, useOutboxSync, useSyncTimeZone } from "../api/hooks";
import { BrandLogo, useBrandName } from "../lib/brand";
import { useT } from "../lib/lang";
import { SECTIONS, useAvailableSections } from "../lib/sections";
import { AccountMenu } from "./AccountMenu";
import { Icon } from "./Icon";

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

/** Marks a development or staging server, in the page and in the tab's title, so it isn't taken for production. */
export function EnvBadge() {
  const env = useEnvironment();
  const name = useBrandName();
  const t = useT();
  const label = env && env !== "production" ? t.env[env] : null;
  useEffect(() => {
    document.title = label ? `${label} · ${name}` : name;
  }, [label, name]);
  if (!env || !label) return null;
  return (
    <span className={`env-badge env-${env}`} title={t.env.title}>
      {label}
    </span>
  );
}

export function Layout() {
  const { data: me } = useMe();
  const brandName = useBrandName();
  const hasLogo = !!useBrand().data?.logo_url;
  const sections = useAvailableSections() ?? [];
  const hasMaterials = (useMaterials(!!me).data?.length ?? 0) > 0; // listed, locked or not
  const t = useT();
  useSyncTimeZone(!!me);
  useOutboxSync(me?.id ?? null); // answers given without the connection
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand">
          {hasLogo ? <BrandLogo dark className="topbar-logo" /> : brandName}
        </Link>
        <EnvBadge />
        <nav>
          <NavLink to="/" end>
            <Icon icon={House} />
            {t.nav.home}
          </NavLink>
          {sections.map((s) => (
            <NavLink key={s} to={SECTIONS[s].path}>
              <Icon icon={SECTIONS[s].icon} />
              {t.nav[SECTIONS[s].label]}
            </NavLink>
          ))}
          {hasMaterials && (
            <NavLink to="/materials">
              <Icon icon={BookOpen} />
              {t.nav.materials}
            </NavLink>
          )}
          {(me?.role === "owner" || me?.role === "admin") && (
            <NavLink to="/teaching">
              <Icon icon={GraduationCap} />
              {t.nav.teaching}
            </NavLink>
          )}
        </nav>
        <div className="spacer" />
        <AccountMenu />
      </header>
      <main>
        <Outlet />
      </main>
    </div>
  );
}
