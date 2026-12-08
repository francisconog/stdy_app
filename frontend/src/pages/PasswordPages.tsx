/**
 * Setting a password through an e-mailed link, outside the login (accounts/passwords.py):
 * - `/forgot-password` (`ForgotPasswordPage`, linked from the login page): asks for a link by e-mail; the answer is
 *   the same whether or not an account uses the address;
 * - `/set-password/:uid/:token` (`SetPasswordPage`, the link in the e-mail: an admin's invitation or a forgotten
 *   password): checks the link first, then sets the password and logs the account in.
 */
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useAskPasswordLink, usePasswordLink, useSetPassword } from "../api/hooks";
import { useT } from "../lib/lang";
import { LoginShell } from "./LoginPage";

export function ForgotPasswordPage() {
  const ask = useAskPasswordLink();
  const t = useT().login;
  const [email, setEmail] = useState("");

  function submit(e: FormEvent) {
    e.preventDefault();
    ask.mutate(email.trim());
  }

  return (
    <LoginShell onSubmit={submit}>
      <h2>{t.forgotTitle}</h2>
      {ask.isSuccess ? (
        <p role="status">{t.sent}</p>
      ) : (
        <>
          <p className="muted">{t.forgotIntro}</p>
          <label>
            {t.email}
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" autoFocus required />
          </label>
          {ask.isError && <p className="error">{ask.error.message}</p>}
          <button type="submit" className="primary" disabled={ask.isPending}>
            {ask.isPending ? t.sending : t.send}
          </button>
        </>
      )}
      <Link className="login-aside" to="/login">
        {t.backToLogin}
      </Link>
    </LoginShell>
  );
}

export function SetPasswordPage() {
  const { uid = "", token = "" } = useParams();
  const check = usePasswordLink(uid, token);
  const save = useSetPassword();
  const navigate = useNavigate();
  const t = useT();
  const m = t.login;
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const mismatch = again !== "" && again !== password;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (mismatch) return;
    save.mutate({ uid, token, password }, { onSuccess: () => navigate("/", { replace: true }) });
  }

  return (
    <LoginShell onSubmit={submit}>
      <h2>{m.setTitle}</h2>
      {check.isPending && <p className="muted">{m.checking}</p>}
      {check.isError && (
        <>
          <p className="error">{check.error.message}</p>
          <Link className="button" to="/forgot-password">
            {m.askAgain}
          </Link>
        </>
      )}
      {check.data && (
        <>
          <p className="muted">{m.setFor(check.data.username)}</p>
          {/* lets a password manager save the new password under the right account */}
          <input type="text" hidden readOnly value={check.data.username} autoComplete="username" />
          <label>
            {m.newPassword}
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="new-password"
              autoFocus
              required
            />
            <small className="muted">{m.passwordHint}</small>
          </label>
          <label>
            {m.confirm}
            <input
              type="password"
              value={again}
              onChange={(e) => setAgain(e.target.value)}
              autoComplete="new-password"
              required
            />
          </label>
          {mismatch && <p className="error">{m.mismatch}</p>}
          {save.isError && <p className="error">{save.error.message}</p>}
          <button type="submit" className="primary" disabled={save.isPending || mismatch}>
            {save.isPending ? m.saving : m.save}
          </button>
        </>
      )}
      <Link className="login-aside" to="/login">
        {m.backToLogin}
      </Link>
    </LoginShell>
  );
}
