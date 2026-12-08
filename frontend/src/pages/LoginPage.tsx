import { useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";
import { useBrand, useLogin, useMe } from "../api/hooks";
import { EnvBadge } from "../components/Layout";
import { BrandLogo, useBrandName } from "../lib/brand";
import { LangToggle, useT } from "../lib/lang";
import { ThemeToggle } from "../lib/theme";

export function LoginPage() {
  const { data: me } = useMe();
  const login = useLogin();
  const t = useT();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: Location } | null)?.from?.pathname ?? "/";
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  if (me) return <Navigate to={from} replace />;

  function submit(e: FormEvent) {
    e.preventDefault();
    login.mutate({ username, password }, { onSuccess: () => navigate(from, { replace: true }) });
  }

  return (
    <LoginShell onSubmit={submit}>
      <label>
        {t.login.username}
        <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus required />
      </label>
      <label>
        {t.login.password}
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password"
          required
        />
      </label>
      {login.isError && <p className="error">{login.error.message}</p>}
      <button type="submit" className="primary" disabled={login.isPending}>
        {login.isPending ? t.login.submitting : t.login.submit}
      </button>
      <Link className="login-aside" to="/forgot-password">
        {t.login.forgot}
      </Link>
    </LoginShell>
  );
}

/** The login page's frame, also used by the password pages: the theme and language switches, and a card headed by
 * the brand (its logo for the theme's background, or its name). */
export function LoginShell({ onSubmit, children }: { onSubmit?: (e: FormEvent) => void; children: ReactNode }) {
  const brandName = useBrandName();
  const hasLogo = !!useBrand().data?.logo_url;
  return (
    <div className="login">
      <div className="login-toggles">
        <ThemeToggle />
        <LangToggle />
      </div>
      <form onSubmit={onSubmit} className="card">
        {hasLogo ? (
          // the logo stands in for the name (its alt text names the heading)
          <h1 className="login-brand">
            <BrandLogo dark={false} className="login-logo logo-for-light" />
            <BrandLogo dark className="login-logo logo-for-dark" />
            <EnvBadge />
          </h1>
        ) : (
          <h1>
            {brandName} <EnvBadge />
          </h1>
        )}
        {children}
      </form>
    </div>
  );
}
