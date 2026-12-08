/**
 * The teacher's brand (`/teaching/brand`, linked from the teacher's area): the name, the two logos, the icon and the
 * three colors students see on the brand's address. Each brand listing the teacher gets a form (admins: every brand). The
 * colors are previewed as they're picked, in both themes at once: the server derives the palette and says which
 * color is unreadable (POST /teaching/brands/palette, nothing saved), so the preview is what saving gives; the icon
 * is previewed in a browser tab and on a home screen (without one, the initial the server draws). The
 * host and the brand's teachers stay with the admins (the admin site).
 */
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { ApiError, type Schemas } from "../api/client";
import { useCheckPalette, useSaveBrand, useTeachingBrands, type BrandColors } from "../api/hooks";
import { previewStyle } from "../lib/brand";
import { useT } from "../lib/lang";
import { Section } from "./HomePage";

type Brand = Schemas["TeachingBrandOut"];
type Palette = Record<string, string>;

const COLORS = ["accent", "accent_dark", "topbar"] as const;
const HEX = /^#[0-9a-f]{6}$/i;

export function TeachingBrandPage() {
  const brands = useTeachingBrands();
  const t = useT();
  const m = t.teaching;
  return (
    <div className="home teaching">
      <nav>
        <Link className="button" to="/teaching">
          {m.myDecks}
        </Link>
      </nav>
      <div>
        <h1>{m.brandTitle}</h1>
        <p className="muted">{m.brandIntro}</p>
      </div>
      {brands.isPending && <p className="muted">{t.common.loading}</p>}
      {brands.isError && <p className="error">{brands.error.message}</p>}
      {brands.data?.length === 0 && <p className="card empty">{m.noBrand}</p>}
      {brands.data?.map((b) => <BrandForm key={b.id} brand={b} />)}
    </div>
  );
}

function BrandForm({ brand }: { brand: Brand }) {
  const [name, setName] = useState(brand.name);
  const [colors, setColors] = useState<BrandColors>({
    accent: brand.accent,
    accent_dark: brand.accent_dark,
    topbar: brand.topbar,
  });
  const [logo, setLogo] = useState<File | null>(null);
  const [logoDark, setLogoDark] = useState<File | null>(null);
  const [icon, setIcon] = useState<File | null>(null);
  const [removeLogo, setRemoveLogo] = useState(false);
  const [removeLogoDark, setRemoveLogoDark] = useState(false);
  const [removeIcon, setRemoveIcon] = useState(false);
  const [formKey, setFormKey] = useState(0); // clears the file inputs after saving
  const check = useCheckPalette(useDebounced(colors, 250));
  const save = useSaveBrand(brand.id);
  const t = useT();
  const m = t.teaching;

  const palette = useLastGood(check.data?.palette, brand.palette);
  const problems = check.data?.problems ?? {};
  const fields = save.error instanceof ApiError ? save.error.fields : {};
  const newLogo = useObjectUrl(logo);
  const newLogoDark = useObjectUrl(logoDark);
  const newIcon = useObjectUrl(icon);
  // as the server saves them: a file chosen replaces the current one, "Remove" applies without one
  const shownLogo = newLogo ?? (removeLogo ? null : brand.logo_url);
  const shownLogoDark = !shownLogo ? null : (newLogoDark ?? (removeLogoDark ? null : brand.logo_dark_url));
  const shownIcon = newIcon ?? (removeIcon ? null : brand.icon_url);

  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate(
      {
        name,
        ...colors,
        logo,
        logo_dark: logoDark,
        icon,
        remove_logo: removeLogo,
        remove_logo_dark: removeLogoDark,
        remove_icon: removeIcon,
      },
      {
        onSuccess: () => {
          setLogo(null);
          setLogoDark(null);
          setIcon(null);
          setRemoveLogo(false);
          setRemoveLogoDark(false);
          setRemoveIcon(false);
          setFormKey((k) => k + 1);
        },
      },
    );
  }

  const hints = { accent: m.accentHint, accent_dark: m.accentDarkHint, topbar: m.topbarHint };
  const labels = { accent: m.accent, accent_dark: m.accentDark, topbar: m.topbar };

  return (
    <Section title={brand.name}>
      <p className="muted">{m.brandHost(brand.host)}</p>
      <form className="brand-form" onSubmit={submit} key={formKey}>
        <div className="teaching-form">
          <label className="field">
            <span>{m.brandName}</span>
            <input type="text" value={name} required maxLength={80} onChange={(e) => setName(e.target.value)} />
            <small className="muted">{m.brandNameHint}</small>
            {fields.name && <small className="error">{fields.name}</small>}
          </label>
          <LogoField
            label={m.logo}
            hint={m.logoHint}
            current={brand.logo_url}
            removed={removeLogo}
            onFile={setLogo}
            onRemove={setRemoveLogo}
            error={fields.logo}
          />
          <LogoField
            label={m.logoDark}
            hint={m.logoDarkHint}
            current={brand.logo_dark_url}
            removed={removeLogoDark}
            onFile={setLogoDark}
            onRemove={setRemoveLogoDark}
            error={fields.logo_dark}
            dark
          />
          <LogoField
            label={m.icon}
            hint={m.iconHint}
            current={brand.icon_url}
            removed={removeIcon}
            onFile={setIcon}
            onRemove={setRemoveIcon}
            error={fields.icon}
          />
          {COLORS.map((c) => (
            <div className="field" key={c}>
              <span>{labels[c]}</span>
              <div className="color-pick">
                <input
                  type="color"
                  aria-label={labels[c]}
                  value={HEX.test(colors[c]) ? colors[c] : "#000000"}
                  onChange={(e) => setColors({ ...colors, [c]: e.target.value })}
                />
                <input
                  type="text"
                  aria-label={labels[c]}
                  value={colors[c]}
                  maxLength={7}
                  spellCheck={false}
                  onChange={(e) => setColors({ ...colors, [c]: e.target.value.trim() })}
                />
              </div>
              <small className="muted">{hints[c]}</small>
              {(problems[c] ?? fields[c]) && <small className="error">{problems[c] ?? fields[c]}</small>}
            </div>
          ))}
        </div>
        <div className="brand-previews" aria-label={m.preview}>
          {(["light", "dark"] as const).map((theme) => (
            <figure key={theme}>
              <figcaption className="muted">{theme === "light" ? m.previewLight : m.previewDark}</figcaption>
              <BrandPreview
                theme={theme}
                palette={palette}
                name={name}
                logo={shownLogoDark ?? shownLogo}
                silhouette={!shownLogoDark}
              />
            </figure>
          ))}
          <figure>
            <figcaption className="muted">{m.previewIcon}</figcaption>
            <IconPreview palette={palette} name={name} icon={shownIcon} />
          </figure>
        </div>
        <div className="actions">
          <button className="primary" type="submit" disabled={save.isPending || Object.keys(problems).length > 0}>
            {save.isPending ? t.common.saving : t.common.save}
          </button>
          {save.isError && <span className="error">{save.error.message}</span>}
          {save.isSuccess && !save.isPending && <span role="status">{t.common.saved}</span>}
        </div>
      </form>
    </Section>
  );
}

function LogoField(props: {
  label: string;
  hint: string;
  current: string | null;
  removed: boolean;
  onFile: (f: File | null) => void;
  onRemove: (r: boolean) => void;
  error?: string;
  dark?: boolean;
}) {
  const t = useT().teaching;
  return (
    <div className="field">
      <span>{props.label}</span>
      <div className="logo-pick">
        {props.current && !props.removed && (
          <img className={`logo-current${props.dark ? " on-dark" : ""}`} src={props.current} alt="" />
        )}
        <input
          type="file"
          aria-label={props.label}
          accept="image/png,image/jpeg,image/webp"
          onChange={(e) => props.onFile(e.target.files?.[0] ?? null)}
        />
        {props.current && (
          <label className="inline">
            <input type="checkbox" checked={props.removed} onChange={(e) => props.onRemove(e.target.checked)} />{" "}
            {t.removeLogo}
          </label>
        )}
      </div>
      <small className="muted">{props.hint}</small>
      {props.error && <small className="error">{props.error}</small>}
    </div>
  );
}

/** A small mock of the app in one theme, wearing the palette: the top bar with its active tab, a link, a label and
 * a button. The brand's colors are set on the mock itself, as the app sets them on <html> (lib/brand.tsx). */
function BrandPreview(props: {
  theme: "light" | "dark";
  palette: Palette;
  name: string;
  logo: string | null;
  silhouette: boolean;
}) {
  const t = useT();
  const m = t.teaching;
  return (
    <div className={`brand-preview ${props.theme}`} style={previewStyle(props.palette, props.theme)}>
      <div className="brand-preview-bar">
        {props.logo ? (
          <img className={`topbar-logo${props.silhouette ? " logo-silhouette" : ""}`} src={props.logo} alt="" />
        ) : (
          <strong>{props.name}</strong>
        )}
        <span className="active">{t.nav.home}</span>
        <span>{t.nav.flashcards}</span>
      </div>
      <div className="brand-preview-body">
        <p>
          <span className="sample-link">{m.sampleLink}</span> <span className="tag">{m.sampleTag}</span>
        </p>
        <span className="button primary">{m.sampleButton}</span>
      </div>
    </div>
  );
}

/** The icon in a browser tab and on a phone's home screen: the one chosen or uploaded, else the brand's initial on
 * its top bar's color, as the server draws it (brands/icons.py). */
function IconPreview({ palette, name, icon }: { palette: Palette; name: string; icon: string | null }) {
  const shown = icon ? (
    <img className="brand-icon" src={icon} alt="" />
  ) : (
    <span className="brand-icon brand-initial" aria-hidden>
      {initial(name)}
    </span>
  );
  return (
    <div className="icon-previews" style={previewStyle(palette, "light")}>
      <div className="icon-tab">
        {shown}
        <span>{name}</span>
      </div>
      <div className="icon-tile">
        {shown}
        <span>{name}</span>
      </div>
    </div>
  );
}

/** The first letter or digit of the name, in upper case (brands/icons.py, `initial`). */
function initial(name: string): string {
  return [...name].find((c) => /[\p{L}\p{N}]/u.test(c))?.toUpperCase() ?? "?";
}

/** `value`, once it has stopped changing for `ms`. */
function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), ms);
    return () => window.clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

/** The latest palette the server derived, kept while a color is being typed (an unfinished one gives none). */
function useLastGood(palette: Palette | undefined, initial: Palette): Palette {
  const last = useRef(initial);
  if (palette && Object.keys(palette).length) last.current = palette;
  return last.current;
}

/** A URL to show a chosen file, released when it changes. */
function useObjectUrl(file: File | null): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!file) return setUrl(null);
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return url;
}
