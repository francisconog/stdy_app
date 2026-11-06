/**
 * The user's account: login and security (e-mail, password), personal information and address, education, and
 * goals (target exams, daily goal). Everything but the e-mail is optional. Each card saves on its own; the
 * profile endpoint takes the whole profile, so a card sends the saved values of the fields it doesn't show.
 */
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { Schemas } from "../api/client";
import {
  useChangeEmail,
  useChangePassword,
  useExams,
  useProfile,
  useSaveEducation,
  useSaveProfile,
  useSaveTargetExams,
  type Profile,
} from "../api/hooks";
import { digits, formatCep, formatPhone, lookupCep } from "../lib/cep";
import { useLocale, useT } from "../lib/lang";

type ProfileIn = Required<Schemas["ProfileIn"]>;
type Education = Schemas["EducationIO"];
type TargetExam = Schemas["TargetExamIn"];

const STATES = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE",
  "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"];

/** The saved profile as the profile endpoint's input. */
function profileIn(p: Profile): ProfileIn {
  return {
    full_name: p.full_name ?? "",
    preferred_name: p.preferred_name ?? "",
    birth_date: p.birth_date ?? null,
    phone: p.phone ?? "",
    postal_code: p.postal_code ?? "",
    street: p.street ?? "",
    number: p.number ?? "",
    complement: p.complement ?? "",
    district: p.district ?? "",
    city: p.city ?? "",
    state: p.state ?? "",
    goals: p.goals ?? "",
    daily_goal: p.daily_goal ?? null,
  };
}

export function AccountPage() {
  const profile = useProfile();
  const t = useT();
  const locale = useLocale();
  if (profile.isPending) return <p className="muted">{t.common.loading}</p>;
  if (profile.isError) return <p className="error">{profile.error.message}</p>;
  const p = profile.data;
  return (
    <div className="account">
      <h1>{t.account.title}</h1>
      <p className="muted">
        {t.account.signedIn} <strong>{p.username}</strong>
        {t.account.since(new Date(p.date_joined).toLocaleDateString(locale))}
        {t.account.privacy}
      </p>
      <Security profile={p} />
      <Personal profile={p} />
      <EducationCard profile={p} />
      <Goals profile={p} />
    </div>
  );
}

// --- shared bits -------------------------------------------------------------------------------------------
function Card({ title, intro, children }: { title: string; intro?: ReactNode; children: ReactNode }) {
  return (
    <section className="card account-card">
      <h2>{title}</h2>
      {intro && <p className="muted">{intro}</p>}
      {children}
    </section>
  );
}

function Field({ label, hint, wide, children }: { label: string; hint?: string; wide?: boolean; children: ReactNode }) {
  return (
    <label className={wide ? "field wide" : "field"}>
      <span>{label}</span>
      {children}
      {hint && <small className="muted">{hint}</small>}
    </label>
  );
}

/** Save button with the outcome of the last save. */
function SaveRow({ pending, error, saved, label }: { pending: boolean; error?: string | null; saved: boolean; label?: string }) {
  const t = useT().common;
  return (
    <div className="save-row">
      <button className="primary" type="submit" disabled={pending}>
        {pending ? t.saving : (label ?? t.save)}
      </button>
      {error ? <span className="error">{error}</span> : saved && <span className="ok-text">{t.saved}</span>}
    </div>
  );
}

const yearOrNull = (v: string) => (v === "" ? null : Number(v));

// --- login and security --------------------------------------------------------------------------------
function Security({ profile }: { profile: Profile }) {
  const changeEmail = useChangeEmail();
  const changePassword = useChangePassword();
  const [email, setEmail] = useState(profile.email);
  const [emailPassword, setEmailPassword] = useState("");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const mismatch = repeat !== "" && next !== repeat;
  const t = useT().account;

  const submitEmail = (e: FormEvent) => {
    e.preventDefault();
    changeEmail.mutate({ email, password: emailPassword }, { onSuccess: () => setEmailPassword("") });
  };
  const submitPassword = (e: FormEvent) => {
    e.preventDefault();
    if (mismatch) return;
    changePassword.mutate(
      { current_password: current, new_password: next },
      { onSuccess: () => [setCurrent, setNext, setRepeat].forEach((set) => set("")) },
    );
  };

  return (
    <Card title={t.security}>
      <form onSubmit={submitEmail} className="form-grid">
        <Field label={t.email} hint={profile.email ? undefined : t.emailHint}>
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        </Field>
        <Field label={t.currentPassword} hint={t.currentForEmail}>
          <input type="password" required value={emailPassword} onChange={(e) => setEmailPassword(e.target.value)}
            autoComplete="current-password" />
        </Field>
        <SaveRow pending={changeEmail.isPending} error={changeEmail.error?.message} saved={changeEmail.isSuccess}
          label={t.changeEmail} />
      </form>
      <form onSubmit={submitPassword} className="form-grid">
        <Field label={t.currentPassword}>
          <input type="password" required value={current} onChange={(e) => setCurrent(e.target.value)}
            autoComplete="current-password" />
        </Field>
        <Field label={t.newPassword} hint={t.newPasswordHint}>
          <input type="password" required value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />
        </Field>
        <Field label={t.newPasswordAgain}>
          <input type="password" required value={repeat} onChange={(e) => setRepeat(e.target.value)}
            autoComplete="new-password" aria-invalid={mismatch} />
        </Field>
        <SaveRow pending={changePassword.isPending} saved={changePassword.isSuccess} label={t.changePassword}
          error={mismatch ? t.mismatch : changePassword.error?.message} />
      </form>
    </Card>
  );
}

// --- personal information and address ------------------------------------------------------------------------
function Personal({ profile }: { profile: Profile }) {
  const save = useSaveProfile();
  const [form, setForm] = useState(() => ({ ...profileIn(profile), phone: formatPhone(profile.phone ?? ""),
    postal_code: formatCep(profile.postal_code ?? "") }));
  const [cepStatus, setCepStatus] = useState<"idle" | "looking" | "not-found">("idle");
  const lookup = useRef<AbortController | null>(null);
  const set = <K extends keyof ProfileIn>(key: K, value: ProfileIn[K]) => setForm((f) => ({ ...f, [key]: value }));
  const t = useT().account;

  // a complete CEP fills in the street, district, city and state (the number and complement stay)
  const cep = digits(form.postal_code);
  useEffect(() => {
    if (cep.length !== 8 || cep === profile.postal_code) return;
    lookup.current?.abort();
    const controller = new AbortController();
    lookup.current = controller;
    setCepStatus("looking");
    lookupCep(cep, controller.signal).then((address) => {
      if (controller.signal.aborted) return;
      setCepStatus(address ? "idle" : "not-found");
      if (address) setForm((f) => ({ ...f, ...address }));
    });
    return () => controller.abort();
  }, [cep, profile.postal_code]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate({ ...profileIn(profile), ...form, goals: profile.goals ?? "", daily_goal: profile.daily_goal ?? null });
  };

  return (
    <Card title={t.personal} intro={t.personalIntro}>
      <form onSubmit={submit} className="form-grid">
        <Field label={t.fullName} wide>
          <input value={form.full_name} maxLength={150} onChange={(e) => set("full_name", e.target.value)} autoComplete="name" />
        </Field>
        <Field label={t.callYou} hint={t.callYouHint}>
          <input value={form.preferred_name} maxLength={60} onChange={(e) => set("preferred_name", e.target.value)}
            autoComplete="nickname" />
        </Field>
        <Field label={t.birthDate}>
          <input type="date" value={form.birth_date ?? ""} onChange={(e) => set("birth_date", e.target.value || null)}
            autoComplete="bday" />
        </Field>
        <Field label={t.phone} hint={t.phoneHint}>
          <input type="tel" value={form.phone} maxLength={20} onChange={(e) => set("phone", e.target.value)}
            onBlur={() => set("phone", formatPhone(form.phone))} autoComplete="tel-national" />
        </Field>

        <h3 className="wide">{t.address}</h3>
        <Field label={t.cep}
          hint={cepStatus === "looking" ? t.cepLooking : cepStatus === "not-found" ? t.cepNotFound : t.cepHint}>
          <input inputMode="numeric" value={form.postal_code} onChange={(e) => set("postal_code", formatCep(e.target.value))}
            autoComplete="postal-code" placeholder="00000-000" />
        </Field>
        <Field label={t.street} wide>
          <input value={form.street} maxLength={150} onChange={(e) => set("street", e.target.value)} autoComplete="address-line1" />
        </Field>
        <Field label={t.number}>
          <input value={form.number} maxLength={20} onChange={(e) => set("number", e.target.value)} />
        </Field>
        <Field label={t.complement}>
          <input value={form.complement} maxLength={100} onChange={(e) => set("complement", e.target.value)}
            autoComplete="address-line2" />
        </Field>
        <Field label={t.district}>
          <input value={form.district} maxLength={100} onChange={(e) => set("district", e.target.value)} />
        </Field>
        <Field label={t.city}>
          <input value={form.city} maxLength={100} onChange={(e) => set("city", e.target.value)} autoComplete="address-level2" />
        </Field>
        <Field label={t.state}>
          <select value={form.state} onChange={(e) => set("state", e.target.value)} autoComplete="address-level1">
            <option value="">–</option>
            {STATES.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </Field>
        <SaveRow pending={save.isPending} error={save.error?.message} saved={save.isSuccess} />
      </form>
    </Card>
  );
}

// --- education -------------------------------------------------------------------------------------------
function EducationCard({ profile }: { profile: Profile }) {
  const save = useSaveEducation();
  const [rows, setRows] = useState<Education[]>(profile.education);
  const update = (i: number, patch: Partial<Education>) => setRows((r) => r.map((row, j) => (j === i ? { ...row, ...patch } : row)));
  const t = useT().account;
  const remove = useT().common.remove;
  const blank: Education = { level: "bachelor", course: "", institution: "", start_year: null, end_year: null, status: "in_progress" };

  return (
    <Card title={t.education}>
      <form onSubmit={(e) => (e.preventDefault(), save.mutate(rows))}>
        {rows.length === 0 && <p className="muted">{t.nothingYet}</p>}
        {rows.map((row, i) => (
          <fieldset key={i} className="form-grid list-row">
            <Field label={t.level}>
              <select value={row.level} onChange={(e) => update(i, { level: e.target.value as Education["level"] })}>
                {Object.entries(t.levels).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </Field>
            <Field label={t.course}>
              <input value={row.course ?? ""} maxLength={150} onChange={(e) => update(i, { course: e.target.value })}
                placeholder={t.coursePlaceholder} />
            </Field>
            <Field label={t.institution}>
              <input value={row.institution ?? ""} maxLength={150} onChange={(e) => update(i, { institution: e.target.value })}
                placeholder="UFC" />
            </Field>
            <Field label={t.status}>
              <select value={row.status ?? "completed"} onChange={(e) => update(i, { status: e.target.value as Education["status"] })}>
                {Object.entries(t.statuses).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </Field>
            <Field label={t.startYear}>
              <input type="number" min={1940} max={2100} value={row.start_year ?? ""}
                onChange={(e) => update(i, { start_year: yearOrNull(e.target.value) })} />
            </Field>
            <Field label={row.status === "in_progress" ? t.expectedEnd : t.endYear}>
              <input type="number" min={1940} max={2100} value={row.end_year ?? ""}
                onChange={(e) => update(i, { end_year: yearOrNull(e.target.value) })} />
            </Field>
            <button type="button" className="link remove" onClick={() => setRows((r) => r.filter((_, j) => j !== i))}>
              {remove}
            </button>
          </fieldset>
        ))}
        <div className="save-row">
          <button type="button" onClick={() => setRows((r) => [...r, blank])} disabled={rows.length >= 20}>
            {t.addEducation}
          </button>
        </div>
        <SaveRow pending={save.isPending} error={save.error?.message} saved={save.isSuccess} />
      </form>
    </Card>
  );
}

// --- goals ---------------------------------------------------------------------------------------------
function Goals({ profile }: { profile: Profile }) {
  const saveProfile = useSaveProfile();
  const saveTargets = useSaveTargetExams();
  const exams = useExams();
  const [targets, setTargets] = useState<TargetExam[]>(profile.target_exams.map(({ name, date }) => ({ name, date })));
  const [goals, setGoals] = useState(profile.goals ?? "");
  const [dailyGoal, setDailyGoal] = useState(profile.daily_goal?.toString() ?? "");
  const update = (i: number, patch: Partial<TargetExam>) =>
    setTargets((t) => t.map((row, j) => (j === i ? { ...row, ...patch } : row)));
  const linked = new Map(profile.target_exams.map((x) => [x.name, x.exam]));
  const messages = useT();
  const t = messages.account;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const kept = targets.filter((t) => t.name.trim());
    try {
      await saveTargets.mutateAsync(kept);
    } catch {
      return; // the error shows below the form
    }
    saveProfile.mutate({ ...profileIn(profile), goals, daily_goal: dailyGoal === "" ? null : Number(dailyGoal) });
  };
  const pending = saveProfile.isPending || saveTargets.isPending;
  const error = saveTargets.error?.message ?? saveProfile.error?.message;

  return (
    <Card title={t.goals} intro={t.goalsIntro}>
      <form onSubmit={submit}>
        <datalist id="app-exams">
          {exams.data?.filter((x) => x.item_type === "question").map((x) => <option key={x.slug} value={x.title} />)}
        </datalist>
        <h3>{t.targetExams}</h3>
        {targets.length === 0 && <p className="muted">{t.noTargets}</p>}
        {targets.map((target, i) => (
          <fieldset key={i} className="form-grid list-row">
            <Field label={t.exam} wide hint={linked.get(target.name) ? t.linked : undefined}>
              <input list="app-exams" value={target.name} maxLength={150} required onChange={(e) => update(i, { name: e.target.value })}
                placeholder={t.examPlaceholder} />
            </Field>
            <Field label={t.date}>
              <input type="date" value={target.date ?? ""} onChange={(e) => update(i, { date: e.target.value || null })} />
            </Field>
            <button type="button" className="link remove" onClick={() => setTargets((x) => x.filter((_, j) => j !== i))}>
              {messages.common.remove}
            </button>
          </fieldset>
        ))}
        <div className="save-row">
          <button type="button" onClick={() => setTargets((x) => [...x, { name: "", date: null }])} disabled={targets.length >= 20}>
            {t.addTarget}
          </button>
        </div>
        <div className="form-grid">
          <Field label={t.studyingFor} wide>
            <textarea value={goals} maxLength={2000} rows={3} onChange={(e) => setGoals(e.target.value)}
              placeholder={t.studyingForPlaceholder} />
          </Field>
          <Field label={t.dailyGoal} hint={t.dailyGoalHint}>
            <input type="number" min={1} max={1000} value={dailyGoal} onChange={(e) => setDailyGoal(e.target.value)} />
          </Field>
        </div>
        <SaveRow pending={pending} error={error} saved={saveProfile.isSuccess && saveTargets.isSuccess} />
      </form>
    </Card>
  );
}
