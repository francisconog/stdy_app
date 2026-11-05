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

type ProfileIn = Required<Schemas["ProfileIn"]>;
type Education = Schemas["EducationIO"];
type TargetExam = Schemas["TargetExamIn"];

const STATES = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE",
  "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"];

const LEVELS: Record<Education["level"], string> = {
  high_school: "High school",
  technical: "Technical",
  bachelor: "Undergraduate",
  specialization: "Specialization / MBA",
  master: "Master's",
  doctorate: "Doctorate",
  other: "Other",
};

const STATUSES: Record<NonNullable<Education["status"]>, string> = {
  in_progress: "In progress",
  completed: "Completed",
  incomplete: "Not completed",
};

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
  if (profile.isPending) return <p className="muted">Loading…</p>;
  if (profile.isError) return <p className="error">{profile.error.message}</p>;
  const p = profile.data;
  return (
    <div className="account">
      <h1>Account</h1>
      <p className="muted">
        Signed in as <strong>{p.username}</strong> · member since {new Date(p.date_joined).toLocaleDateString()}. Only
        you (and the platform's administrators) can see this information.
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
function SaveRow({ pending, error, saved, label = "Save" }: { pending: boolean; error?: string | null; saved: boolean; label?: string }) {
  return (
    <div className="save-row">
      <button className="primary" type="submit" disabled={pending}>
        {pending ? "Saving…" : label}
      </button>
      {error ? <span className="error">{error}</span> : saved && <span className="ok-text">Saved.</span>}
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
    <Card title="Login and security">
      <form onSubmit={submitEmail} className="form-grid">
        <Field label="E-mail" hint={profile.email ? undefined : "Required: it's how we'll reach you and reset your password."}>
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        </Field>
        <Field label="Current password" hint="Needed to change the e-mail.">
          <input type="password" required value={emailPassword} onChange={(e) => setEmailPassword(e.target.value)}
            autoComplete="current-password" />
        </Field>
        <SaveRow pending={changeEmail.isPending} error={changeEmail.error?.message} saved={changeEmail.isSuccess}
          label="Change e-mail" />
      </form>
      <form onSubmit={submitPassword} className="form-grid">
        <Field label="Current password">
          <input type="password" required value={current} onChange={(e) => setCurrent(e.target.value)}
            autoComplete="current-password" />
        </Field>
        <Field label="New password" hint="At least 8 characters, not a common one.">
          <input type="password" required value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />
        </Field>
        <Field label="New password again">
          <input type="password" required value={repeat} onChange={(e) => setRepeat(e.target.value)}
            autoComplete="new-password" aria-invalid={mismatch} />
        </Field>
        <SaveRow pending={changePassword.isPending} saved={changePassword.isSuccess} label="Change password"
          error={mismatch ? "The new passwords don't match." : changePassword.error?.message} />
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
    <Card title="Personal information" intro="All optional. The address will only be required to buy a subscription.">
      <form onSubmit={submit} className="form-grid">
        <Field label="Full name" wide>
          <input value={form.full_name} maxLength={150} onChange={(e) => set("full_name", e.target.value)} autoComplete="name" />
        </Field>
        <Field label="What should we call you?" hint="Shown at the top of the app.">
          <input value={form.preferred_name} maxLength={60} onChange={(e) => set("preferred_name", e.target.value)}
            autoComplete="nickname" />
        </Field>
        <Field label="Birth date">
          <input type="date" value={form.birth_date ?? ""} onChange={(e) => set("birth_date", e.target.value || null)}
            autoComplete="bday" />
        </Field>
        <Field label="Phone" hint="With area code (DDD).">
          <input type="tel" value={form.phone} maxLength={20} onChange={(e) => set("phone", e.target.value)}
            onBlur={() => set("phone", formatPhone(form.phone))} autoComplete="tel-national" />
        </Field>

        <h3 className="wide">Address</h3>
        <Field label="CEP"
          hint={cepStatus === "looking" ? "Looking up…" : cepStatus === "not-found" ? "CEP not found: fill in the address." : "Fills in the address."}>
          <input inputMode="numeric" value={form.postal_code} onChange={(e) => set("postal_code", formatCep(e.target.value))}
            autoComplete="postal-code" placeholder="00000-000" />
        </Field>
        <Field label="Street" wide>
          <input value={form.street} maxLength={150} onChange={(e) => set("street", e.target.value)} autoComplete="address-line1" />
        </Field>
        <Field label="Number">
          <input value={form.number} maxLength={20} onChange={(e) => set("number", e.target.value)} />
        </Field>
        <Field label="Complement">
          <input value={form.complement} maxLength={100} onChange={(e) => set("complement", e.target.value)}
            autoComplete="address-line2" />
        </Field>
        <Field label="District (bairro)">
          <input value={form.district} maxLength={100} onChange={(e) => set("district", e.target.value)} />
        </Field>
        <Field label="City">
          <input value={form.city} maxLength={100} onChange={(e) => set("city", e.target.value)} autoComplete="address-level2" />
        </Field>
        <Field label="State">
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
  const blank: Education = { level: "bachelor", course: "", institution: "", start_year: null, end_year: null, status: "in_progress" };

  return (
    <Card title="Education">
      <form onSubmit={(e) => (e.preventDefault(), save.mutate(rows))}>
        {rows.length === 0 && <p className="muted">Nothing added yet.</p>}
        {rows.map((row, i) => (
          <fieldset key={i} className="form-grid list-row">
            <Field label="Level">
              <select value={row.level} onChange={(e) => update(i, { level: e.target.value as Education["level"] })}>
                {Object.entries(LEVELS).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </Field>
            <Field label="Course">
              <input value={row.course ?? ""} maxLength={150} onChange={(e) => update(i, { course: e.target.value })}
                placeholder="Computer Science" />
            </Field>
            <Field label="Institution">
              <input value={row.institution ?? ""} maxLength={150} onChange={(e) => update(i, { institution: e.target.value })}
                placeholder="UFC" />
            </Field>
            <Field label="Status">
              <select value={row.status ?? "completed"} onChange={(e) => update(i, { status: e.target.value as Education["status"] })}>
                {Object.entries(STATUSES).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </Field>
            <Field label="Start year">
              <input type="number" min={1940} max={2100} value={row.start_year ?? ""}
                onChange={(e) => update(i, { start_year: yearOrNull(e.target.value) })} />
            </Field>
            <Field label={row.status === "in_progress" ? "Expected end" : "End year"}>
              <input type="number" min={1940} max={2100} value={row.end_year ?? ""}
                onChange={(e) => update(i, { end_year: yearOrNull(e.target.value) })} />
            </Field>
            <button type="button" className="link remove" onClick={() => setRows((r) => r.filter((_, j) => j !== i))}>
              Remove
            </button>
          </fieldset>
        ))}
        <div className="save-row">
          <button type="button" onClick={() => setRows((r) => [...r, blank])} disabled={rows.length >= 20}>
            Add education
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
  const linked = new Map(profile.target_exams.map((t) => [t.name, t.exam]));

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
    <Card title="Goals" intro="Target exams with a date show a countdown on the home page; the daily goal, a progress bar.">
      <form onSubmit={submit}>
        <datalist id="app-exams">
          {exams.data?.filter((x) => x.item_type === "question").map((x) => <option key={x.slug} value={x.title} />)}
        </datalist>
        <h3>Target exams</h3>
        {targets.length === 0 && <p className="muted">None yet: pick an exam of the app or type any other.</p>}
        {targets.map((t, i) => (
          <fieldset key={i} className="form-grid list-row">
            <Field label="Exam" wide hint={linked.get(t.name) ? "Linked to the exam in the app." : undefined}>
              <input list="app-exams" value={t.name} maxLength={150} required onChange={(e) => update(i, { name: e.target.value })}
                placeholder="POSCOMP, Concurso PF 2027, …" />
            </Field>
            <Field label="Date">
              <input type="date" value={t.date ?? ""} onChange={(e) => update(i, { date: e.target.value || null })} />
            </Field>
            <button type="button" className="link remove" onClick={() => setTargets((x) => x.filter((_, j) => j !== i))}>
              Remove
            </button>
          </fieldset>
        ))}
        <div className="save-row">
          <button type="button" onClick={() => setTargets((x) => [...x, { name: "", date: null }])} disabled={targets.length >= 20}>
            Add target exam
          </button>
        </div>
        <div className="form-grid">
          <Field label="What are you studying for?" wide>
            <textarea value={goals} maxLength={2000} rows={3} onChange={(e) => setGoals(e.target.value)}
              placeholder="e.g. a master's place at UFC in 2027" />
          </Field>
          <Field label="Daily goal" hint="Answers per day.">
            <input type="number" min={1} max={1000} value={dailyGoal} onChange={(e) => setDailyGoal(e.target.value)} />
          </Field>
        </div>
        <SaveRow pending={pending} error={error} saved={saveProfile.isSuccess && saveTargets.isSuccess} />
      </form>
    </Card>
  );
}
