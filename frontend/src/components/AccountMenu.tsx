/**
 * The account menu on the top bar (ROADMAP, "The top bar"): a button with the user's initial, on the bar's
 * highlight color, and their name beside it on wide screens. It opens a panel with their name and e-mail, the
 * account page, the theme, the language and logout: settings chosen once, off the bar.
 *
 * A disclosure (a button and the panel it shows), not an ARIA menu, since the panel holds switches: Tab walks
 * through it as through the page. Escape, a click outside, focus leaving it or opening a page closes it.
 */
import { ChevronDown, Languages, LogOut, SunMoon, UserRound } from "lucide-react";
import { useEffect, useId, useRef, useState, type FocusEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { useLogout, useMe } from "../api/hooks";
import { initial } from "../lib/brand";
import { LangToggle, useT } from "../lib/lang";
import { ThemeToggle } from "../lib/theme";
import { Icon } from "./Icon";

export function AccountMenu() {
  const { data: me } = useMe();
  const logout = useLogout();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const t = useT();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  if (!me) return null;
  const name = me.display_name || me.username;
  // Tab past the last item; a click on the panel's text moves focus nowhere (null) and keeps it open
  const blur = (e: FocusEvent) => {
    if (e.relatedTarget && !root.current?.contains(e.relatedTarget)) setOpen(false);
  };

  return (
    <div className="account-menu" ref={root} onBlur={blur}>
      <button
        ref={button}
        type="button"
        className="account-button"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={t.nav.menu(name)}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="account-initial" aria-hidden="true">
          {initial(name)}
        </span>
        <span className="account-name" aria-hidden="true">
          {name}
        </span>
        <Icon icon={ChevronDown} />
      </button>
      <div id={panelId} className="account-panel" hidden={!open}>
        <div className="account-who">
          <strong>{name}</strong>
          <span className="muted">{me.email || me.username}</span>
        </div>
        <Link to="/account" className="account-item" onClick={() => setOpen(false)}>
          <Icon icon={UserRound} />
          {t.nav.account}
        </Link>
        <div className="account-row">
          <span>
            <Icon icon={SunMoon} />
            {t.theme.label}
          </span>
          <ThemeToggle />
        </div>
        <div className="account-row">
          <span>
            <Icon icon={Languages} />
            {t.nav.language}
          </span>
          <LangToggle />
        </div>
        <button
          type="button"
          className="account-item"
          onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/login") })}
        >
          <Icon icon={LogOut} />
          {t.nav.logout}
        </button>
      </div>
    </div>
  );
}
