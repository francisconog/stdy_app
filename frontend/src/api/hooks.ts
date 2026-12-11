/** TanStack Query hooks: one per endpoint the UI uses. Query keys are listed here so invalidation stays in sync. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { outbox, TIMEOUT_MS } from "../lib/outbox";
import { api, ApiError, unwrap, type Schemas } from "./client";

export const keys = {
  me: ["me"] as const,
  health: ["health"] as const,
  brand: ["brand"] as const,
  taxonomy: (type?: ItemType, scope?: Scope) => ["taxonomy", type ?? "all", scope?.exam ?? "", scope?.edition ?? ""] as const,
  decks: ["decks"] as const,
  exams: ["exams"] as const,
  questions: (filters: QuestionFilters) => ["questions", filters] as const,
  question: (uid: string) => ["question", uid] as const,
  explanation: (uid: string) => ["question", uid, "explanation"] as const,
  content: (uid: string) => ["question", uid, "content"] as const,
  overview: (filters: QuestionFilters) => ["overview", filters] as const,
  session: (id: number) => ["session", id] as const,
  sessionNext: (id: number) => ["session", id, "next"] as const,
  profile: ["profile"] as const,
  home: ["home"] as const,
  progress: (exam?: string) => ["progress", exam ?? "all"] as const,
  teachingDecks: ["teaching", "decks"] as const,
  teachingStudents: ["teaching", "students"] as const,
  teachingBrands: ["teaching", "brands"] as const,
  palette: (c: BrandColors) => ["teaching", "palette", c.accent, c.accent_dark, c.topbar] as const,
  teachingStats: (deck: number) => ["teaching", deck, "stats"] as const,
  teachingVersions: (deck: number) => ["teaching", deck, "versions"] as const,
  materials: ["materials"] as const,
  material: (id: number, version?: number) => ["materials", id, version ?? "current"] as const,
  chapter: (id: number, key: string, version?: number) => ["materials", id, version ?? "current", key] as const,
  teachingMaterials: ["teaching", "materials"] as const,
  materialVersions: (id: number) => ["teaching", "materials", id, "versions"] as const,
};

export type BrandColors = Schemas["TeachingPaletteIn"];

/** The two kinds of content, and the app's two sections: Exams (questions) and Flashcards (decks). */
export type ItemType = "question" | "flashcard";

export type QuestionFilters = {
  type?: ItemType;
  board?: string;
  exam?: string;
  edition?: string;
  field?: string;
  course?: string;
  subject?: string;
  status?: string;
  q?: string;
  page?: number;
};

/** An exam, or one of its editions (a flashcard deck is an edition). */
export type Scope = { exam?: string; edition?: string };

export const FILTER_KEYS = ["board", "exam", "edition", "field", "course", "subject", "status", "q"] as const;

/** The logged-in user, or null when logged out (a 401 is not an error here). */
/** The brand of the host the app was opened on (public: the login page wears it too). See src/lib/brand.tsx. */
export function useBrand() {
  return useQuery({
    queryKey: keys.brand,
    queryFn: () => unwrap(api.GET("/api/brand")),
    staleTime: Infinity,
  });
}

/** Which environment the server runs in (APP_ENV): development and staging are marked in the app. */
export function useEnvironment() {
  const { data } = useQuery({
    queryKey: keys.health,
    queryFn: () => unwrap(api.GET("/api/health")),
    staleTime: Infinity,
  });
  return data?.environment;
}

/** The logged-in user, or null; also tells the outbox whose answers it holds (before any page asks it to send). */
export function useMe() {
  return useQuery({
    queryKey: keys.me,
    queryFn: async (): Promise<Schemas["Me"] | null> => {
      try {
        const me = await unwrap(api.GET("/api/auth/me"));
        outbox.setUser(me.id);
        return me;
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: Infinity,
  });
}

export function useLogin() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["LoginIn"]) => unwrap(api.POST("/api/auth/login", { body })),
    onSuccess: (me) => {
      outbox.setUser(me.id);
      client.setQueryData(keys.me, me);
    },
  });
}

/** A forgotten password: e-mails a link to the account using this address (the answer never says whether one
 * does). */
export function useAskPasswordLink() {
  return useMutation({
    mutationFn: (email: string) => unwrap(api.POST("/api/auth/password-link", { body: { email } })),
  });
}

/** Whether a set-password link still works, and whose account it is for. */
export function usePasswordLink(uid: string, token: string) {
  return useQuery({
    queryKey: ["password-link", uid, token],
    queryFn: () => unwrap(api.GET("/api/auth/password-link/{uid}/{token}", { params: { path: { uid, token } } })),
    retry: false,
    staleTime: Infinity,
  });
}

/** Set the password a link is for; the account is then logged in. */
export function useSetPassword() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["SetPasswordIn"]) => unwrap(api.POST("/api/auth/set-password", { body })),
    onSuccess: (me) => {
      outbox.setUser(me.id);
      client.setQueryData(keys.me, me);
    },
  });
}

export function useLogout() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/auth/logout")),
    onSettled: () => {
      outbox.setUser(null); // their answers still waiting stay on the device, for their next login
      client.clear(); // nothing from the previous user stays cached
      client.setQueryData(keys.me, null);
    },
  });
}

/** The taxonomy; with `type`, its counts are of that kind of content only; with `scope`, of that exam or
 * edition (deck) only. */
export function useTaxonomy(type?: ItemType, scope?: Scope) {
  return useQuery({
    queryKey: keys.taxonomy(type, scope),
    queryFn: () => unwrap(api.GET("/api/taxonomy", { params: { query: { type, ...scope } } })),
    placeholderData: keepPreviousData, // keep the selects filled while another scope loads
    staleTime: 5 * 60_000,
  });
}

/** The flashcard decks the user can study, with what's due in each. */
export function useDecks() {
  return useQuery({ queryKey: keys.decks, queryFn: () => unwrap(api.GET("/api/study/decks")) });
}

export function useExams() {
  return useQuery({
    queryKey: keys.exams,
    queryFn: () => unwrap(api.GET("/api/exams")),
    staleTime: 5 * 60_000,
  });
}

export function useQuestions(filters: QuestionFilters) {
  return useQuery({
    queryKey: keys.questions(filters),
    queryFn: () => unwrap(api.GET("/api/questions", { params: { query: filters } })),
    placeholderData: keepPreviousData, // keep the old page on screen while the next one loads
  });
}

export function useQuestion(uid: string) {
  return useQuery({
    queryKey: keys.question(uid),
    queryFn: () => unwrap(api.GET("/api/questions/{uid}", { params: { path: { uid } } })),
  });
}

/** Answer a question: records the attempt and returns the rating options to choose from (useRate). Sent even
 * when the browser thinks it's offline (networkMode "always"), and given up after a while: a failure for want of
 * a connection goes to the outbox (lib/outbox.ts) instead of waiting. */
export function useAnswer(uid: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["AttemptIn"]) =>
      unwrap(
        api.POST("/api/questions/{uid}/attempts", {
          params: { path: { uid } },
          body,
          signal: AbortSignal.timeout(TIMEOUT_MS),
        }),
      ),
    networkMode: "always",
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["questions"] }); // seen/correct markers in lists
      client.invalidateQueries({ queryKey: keys.question(uid) }); // the record shown on the page
      client.invalidateQueries({ queryKey: ["overview"] });
      client.invalidateQueries({ queryKey: keys.home });
      client.invalidateQueries({ queryKey: ["progress"] });
    },
  });
}

/** Rate an answer (1 Again = repeat soon, 2 Hard, 3 Good, 4 Easy): reviews the subject's FSRS card and puts the
 * question in or out of the repeat queue. */
export function useRate(uid: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ attemptId, rating }: { attemptId: number; rating: number }) =>
      unwrap(
        api.POST("/api/attempts/{attempt_id}/rating", {
          params: { path: { attempt_id: attemptId } },
          body: { rating },
          signal: AbortSignal.timeout(TIMEOUT_MS),
        }),
      ),
    networkMode: "always",
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["overview"] });
      client.invalidateQueries({ queryKey: ["questions"] }); // status=repeat lists
      client.invalidateQueries({ queryKey: keys.question(uid), exact: true }); // the "in repeat queue" tag
      client.invalidateQueries({ queryKey: keys.home });
      client.invalidateQueries({ queryKey: ["progress"] });
    },
  });
}

/** Put a question in (or take it out of) the user's repeat queue. */
export function useSetRepeat(uid: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (repeat: boolean) =>
      unwrap(api.PUT("/api/questions/{uid}/repeat", { params: { path: { uid } }, body: { repeat } })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keys.question(uid) });
      client.invalidateQueries({ queryKey: ["overview"] });
    },
  });
}

/** The question's explanations (the default and the user's own). Only fetched once enabled, i.e. when the user
 * chooses to see them. */
export function useExplanation(uid: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.explanation(uid),
    queryFn: () => unwrap(api.GET("/api/questions/{uid}/explanation", { params: { path: { uid } } })),
    enabled,
  });
}

/** Save the user's own explanation ("mine"; empty text removes it) or the default one (question owners only). */
export function useSaveExplanation(uid: string, which: "mine" | "default") {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (text: string) =>
      unwrap(
        which === "mine"
          ? api.PUT("/api/questions/{uid}/explanation/mine", { params: { path: { uid } }, body: { text } })
          : api.PUT("/api/questions/{uid}/explanation", { params: { path: { uid } }, body: { text } }),
      ),
    onSuccess: (data) => {
      client.setQueryData(keys.explanation(uid), data);
      client.invalidateQueries({ queryKey: keys.question(uid), exact: true }); // has_explanation flags
    },
  });
}

/** A question as stored, answer key included, for editing (the deck's owner or an admin). */
export function useQuestionContent(uid: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.content(uid),
    queryFn: () => unwrap(api.GET("/api/questions/{uid}/content", { params: { path: { uid } } })),
    enabled,
    staleTime: 0,
  });
}

/** Save an edited question (the deck's owner or an admin); the page and the lists show the new text. */
export function useSaveQuestionContent(uid: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["ContentIn"]) =>
      unwrap(api.PUT("/api/questions/{uid}/content", { params: { path: { uid } }, body })),
    onSuccess: (data) => {
      client.setQueryData(keys.content(uid), data);
      client.invalidateQueries({ queryKey: keys.question(uid), exact: true });
      client.invalidateQueries({ queryKey: ["questions"] }); // excerpts
    },
  });
}

/** What a study session with these filters would draw from (questions, new, due subjects, repeat queue). */
export function useOverview(filters: QuestionFilters, enabled = true) {
  return useQuery({
    queryKey: keys.overview(filters),
    queryFn: () => unwrap(api.GET("/api/study/overview", { params: { query: filters } })),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useStartSession() {
  return useMutation({
    mutationFn: (filters: QuestionFilters) => unwrap(api.POST("/api/study/sessions", { body: { filters } })),
  });
}

export function useSession(id: number) {
  return useQuery({
    queryKey: keys.session(id),
    queryFn: () => unwrap(api.GET("/api/study/sessions/{session_id}", { params: { path: { session_id: id } } })),
  });
}

/** The answers waiting in the outbox weren't all sent: the session can't pick the next item without them. */
export class OfflineError extends Error {}

const OFFLINE_FOR_MS = 60_000; // after a failed send, cards go on from those ahead without waiting, this long

/** The question the session serves now, and with `ahead()` > 0 that many after it, with the answer keys, for going on
 * through a lost connection (StudyPage). Only refreshed on purpose (after answering or skipping); answers waiting in
 * the outbox are sent first, so the server picks knowing them. Not retried: a failure means the cards ahead. */
export function useSessionNext(id: number, ahead: () => number) {
  return useQuery({
    queryKey: keys.sessionNext(id),
    queryFn: async () => {
      // the connection was just found missing: the outbox tries meanwhile, the next card doesn't wait for it
      if (outbox.size > 0 && outbox.failedWithin(OFFLINE_FOR_MS)) {
        void outbox.flush();
        throw new OfflineError("offline");
      }
      if (!(await outbox.flush())) throw new OfflineError("offline");
      return unwrap(
        api.GET("/api/study/sessions/{session_id}/next", {
          params: { path: { session_id: id }, query: { ahead: ahead() } },
          signal: AbortSignal.timeout(TIMEOUT_MS),
        }),
      );
    },
    staleTime: Infinity,
    retry: false,
    networkMode: "always",
  });
}

/** Keep these questions (and a flashcard's explanation) in the cache for a while, to show them without the
 * connection. */
export function usePrefetchQuestions() {
  const client = useQueryClient();
  return (uids: string[]) => {
    for (const uid of uids) {
      client
        .fetchQuery({
          queryKey: keys.question(uid),
          queryFn: () => unwrap(api.GET("/api/questions/{uid}", { params: { path: { uid } } })),
          gcTime: 60 * 60_000,
        })
        .then((q) => {
          if (q.flashcard && (q.has_explanation || q.has_my_explanation))
            client.prefetchQuery({
              queryKey: keys.explanation(uid),
              queryFn: () => unwrap(api.GET("/api/questions/{uid}/explanation", { params: { path: { uid } } })),
              gcTime: 60 * 60_000,
            });
        })
        .catch(() => {}); // no connection already: the card can't be shown offline, the session skips it
    }
  };
}

/** Sends the answers waiting in the outbox (lib/outbox.ts) for the logged-in user (useMe tells it whose): at once,
 * when the browser is back online, and every half minute while any wait; then refreshes what they changed. */
export function useOutboxSync(userId: number | null) {
  const client = useQueryClient();
  useEffect(() => {
    if (userId === null) return;
    outbox.onSent = () => {
      // a session's counters, not the item it serves: that changes only on purpose (useSessionNext)
      client.invalidateQueries({ predicate: (q) => q.queryKey[0] === "session" && q.queryKey.length === 2 });
      for (const key of [keys.home, keys.decks, ["progress"], ["overview"], ["questions"]])
        client.invalidateQueries({ queryKey: key });
    };
    const flush = () => void outbox.flush();
    flush();
    window.addEventListener("online", flush);
    const timer = window.setInterval(() => outbox.size > 0 && flush(), 30_000);
    return () => {
      window.removeEventListener("online", flush);
      window.clearInterval(timer);
      outbox.onSent = () => {};
    };
  }, [userId, client]);
}


export function useSkip(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (uid: string) =>
      unwrap(api.POST("/api/study/sessions/{session_id}/skip", { params: { path: { session_id: id } }, body: { uid } })),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.sessionNext(id) }),
  });
}

export function useEndSession(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/study/sessions/{session_id}/end", { params: { path: { session_id: id } } })),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.session(id) }),
  });
}

// --- the user's account (/api/me) ---------------------------------------------------------------------
export type Profile = Schemas["ProfileOut"];

export function useProfile() {
  return useQuery({ queryKey: keys.profile, queryFn: () => unwrap(api.GET("/api/me/profile")) });
}

/** After a profile change: the new profile, and the name in the top bar (/auth/me). */
function useProfileSaved() {
  const client = useQueryClient();
  return (profile: Profile) => {
    client.setQueryData(keys.profile, profile);
    client.invalidateQueries({ queryKey: keys.me });
    client.invalidateQueries({ queryKey: keys.home }); // daily goal, next exam
  };
}

export function useSaveProfile() {
  const saved = useProfileSaved();
  return useMutation({
    mutationFn: (body: Schemas["ProfileIn"]) => unwrap(api.PUT("/api/me/profile", { body })),
    onSuccess: saved,
  });
}

export function useSaveEducation() {
  const saved = useProfileSaved();
  return useMutation({
    mutationFn: (body: Schemas["EducationIO"][]) => unwrap(api.PUT("/api/me/education", { body })),
    onSuccess: saved,
  });
}

export function useSaveTargetExams() {
  const saved = useProfileSaved();
  return useMutation({
    mutationFn: (body: Schemas["TargetExamIn"][]) => unwrap(api.PUT("/api/me/target-exams", { body })),
    onSuccess: saved,
  });
}

export function useChangeEmail() {
  const saved = useProfileSaved();
  return useMutation({
    mutationFn: (body: Schemas["EmailIn"]) => unwrap(api.POST("/api/me/email", { body })),
    onSuccess: saved,
  });
}

export function useChangePassword() {
  return useMutation({
    mutationFn: (body: Schemas["PasswordIn"]) => unwrap(api.POST("/api/me/password", { body })),
  });
}

/** Days in the stats are the user's days: save the browser's time zone when the server has another one. Not a
 * setting the user sees; runs once per visit. */
export function useSyncTimeZone(enabled: boolean) {
  const client = useQueryClient();
  const profile = useQuery({ queryKey: keys.profile, queryFn: () => unwrap(api.GET("/api/me/profile")), enabled });
  const zone = browserTimeZone();
  const save = useMutation({
    mutationFn: (time_zone: string) => unwrap(api.PUT("/api/me/time-zone", { body: { time_zone } })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keys.profile });
      client.invalidateQueries({ queryKey: keys.home });
    },
  });
  const current = profile.data?.time_zone;
  const { mutate, isIdle } = save;
  useEffect(() => {
    if (zone && current !== undefined && current !== zone && isIdle) mutate(zone);
  }, [zone, current, isIdle, mutate]);
}

function browserTimeZone(): string | null {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || null;
  } catch {
    return null;
  }
}

// --- the home page ----------------------------------------------------------------------------------
export function useHome() {
  return useQuery({ queryKey: keys.home, queryFn: () => unwrap(api.GET("/api/study/home")) });
}

/** Per subject with exam questions: how far the user got (in one exam, if given). */
export function useProgress(exam?: string) {
  return useQuery({
    queryKey: keys.progress(exam),
    queryFn: () => unwrap(api.GET("/api/study/progress", { params: { query: { exam } } })),
    placeholderData: keepPreviousData,
  });
}

// --- teaching (deck owners: "Professor(a)") ---------------------------------------------------------------
/** The decks this user manages: their own (admins: every deck). */
export function useTeachingDecks() {
  return useQuery({
    queryKey: keys.teachingDecks,
    queryFn: () => unwrap(api.GET("/api/teaching/decks")),
  });
}

/** Rename a deck, or publish, archive or turn it back into a draft. */
export function useUpdateDeck(deck: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["TeachingDeckIn"]) =>
      unwrap(api.PATCH("/api/teaching/decks/{deck_id}", { params: { path: { deck_id: deck } }, body })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keys.teachingDecks });
      client.invalidateQueries({ queryKey: keys.decks }); // the Flashcards section shows the title
      client.invalidateQueries({ queryKey: keys.exams });
    },
  });
}

export type DeckUpload = { file: File; title?: string; rights: boolean; apply?: boolean };

function uploadForm({ file, title, rights, apply }: DeckUpload): FormData {
  const form = new FormData();
  form.append("file", file);
  if (title) form.append("title", title);
  form.append("rights", String(rights));
  if (apply) form.append("apply", "true");
  return form;
}

/** The brands the teacher may edit (admins: every one). */
export function useTeachingBrands() {
  return useQuery({ queryKey: keys.teachingBrands, queryFn: () => unwrap(api.GET("/api/teaching/brands")) });
}

/** The palette three colors give and what's unreadable in it (the brand page's preview; nothing is saved). */
export function useCheckPalette(colors: BrandColors) {
  return useQuery({
    queryKey: keys.palette(colors),
    queryFn: () => unwrap(api.POST("/api/teaching/brands/palette", { body: colors })),
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

export type BrandSave = BrandColors & {
  name: string;
  logo: File | null;
  logo_dark: File | null;
  icon: File | null;
  remove_logo: boolean;
  remove_logo_dark: boolean;
  remove_icon: boolean;
};

function brandForm(save: BrandSave): FormData {
  const form = new FormData();
  for (const key of ["name", "accent", "accent_dark", "topbar"] as const) form.append(key, save[key]);
  if (save.logo) form.append("logo", save.logo);
  if (save.logo_dark) form.append("logo_dark", save.logo_dark);
  if (save.icon) form.append("icon", save.icon);
  form.append("remove_logo", String(save.remove_logo));
  form.append("remove_logo_dark", String(save.remove_logo_dark));
  form.append("remove_icon", String(save.remove_icon));
  return form;
}

/** Save a brand's name, colors, logos and icon; the app wears them at once when it's this host's brand. */
export function useSaveBrand(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (save: BrandSave) =>
      unwrap(
        api.POST("/api/teaching/brands/{brand_id}", {
          params: { path: { brand_id: id } },
          body: save as never,
          bodySerializer: () => brandForm(save),
        }),
      ),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keys.teachingBrands });
      client.invalidateQueries({ queryKey: keys.brand });
    },
  });
}

/** Upload an Anki package as a new deck (a draft). A new version of a deck is previewed first:
 * `usePreviewVersion`. */
export function useUploadDeck() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (upload: DeckUpload) =>
      unwrap(api.POST("/api/teaching/decks", { body: upload as never, bodySerializer: () => uploadForm(upload) })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["teaching"] });
      client.invalidateQueries({ queryKey: keys.decks });
      client.invalidateQueries({ queryKey: keys.exams });
    },
  });
}

/** A deck's versions, newest first; a preview not applied yet comes first. */
export function useDeckVersions(deck: number) {
  return useQuery({
    queryKey: keys.teachingVersions(deck),
    queryFn: () =>
      unwrap(api.GET("/api/teaching/decks/{deck_id}/versions", { params: { path: { deck_id: deck } } })),
  });
}

/** After a version is applied the deck's cards change: every list showing them is refreshed. */
function refreshDeck(client: ReturnType<typeof useQueryClient>) {
  client.invalidateQueries({ queryKey: ["teaching"] });
  client.invalidateQueries({ queryKey: keys.decks });
  client.invalidateQueries({ queryKey: keys.exams });
  client.invalidateQueries({ queryKey: ["questions"] });
  client.invalidateQueries({ queryKey: ["question"] });
}

/** Upload a new version of a deck: applied at once (`apply`, one click), or else a preview of what it would
 * change, nothing applied yet. */
export function useUploadVersion(deck: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (upload: DeckUpload) =>
      unwrap(
        api.POST("/api/teaching/decks/{deck_id}/versions", {
          params: { path: { deck_id: deck } },
          body: upload as never,
          bodySerializer: () => uploadForm(upload),
        }),
      ),
    onSuccess: (_, upload) =>
      upload.apply ? refreshDeck(client) : client.invalidateQueries({ queryKey: keys.teachingVersions(deck) }),
  });
}

/** Apply a previewed version. */
export function useApplyVersion(deck: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (version: number) =>
      unwrap(
        api.POST("/api/teaching/decks/{deck_id}/versions/{version_id}/apply", {
          params: { path: { deck_id: deck, version_id: version } },
        }),
      ),
    onSuccess: () => refreshDeck(client),
  });
}

/** Drop a preview that wasn't applied. */
export function useCancelVersion(deck: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (version: number) =>
      unwrap(
        api.DELETE("/api/teaching/decks/{deck_id}/versions/{version_id}", {
          params: { path: { deck_id: deck, version_id: version } },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.teachingVersions(deck) }),
  });
}

/** Where a version's .apkg downloads from (a plain link: the session cookie goes with it). */
export const versionPackageUrl = (deck: number, version: number) =>
  `/api/teaching/decks/${deck}/versions/${version}/package`;

/** Who has the teacher's catalog, and at which level (not what they studied: statistics are aggregate only). */
export function useTeachingStudents() {
  return useQuery({
    queryKey: keys.teachingStudents,
    queryFn: () => unwrap(api.GET("/api/teaching/students")),
  });
}

/** Give a student the teacher's catalog at a level (a higher level than they have is an upgrade). */
export function useAddStudent() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["TeachingStudentIn"]) => unwrap(api.POST("/api/teaching/students", { body })),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.teachingStudents }),
  });
}

/** A deck's statistics over its students; `available` is false below the minimum number of students. */
export function useDeckStats(deck: number) {
  return useQuery({
    queryKey: keys.teachingStats(deck),
    queryFn: () => unwrap(api.GET("/api/teaching/decks/{deck_id}/stats", { params: { path: { deck_id: deck } } })),
  });
}

// --- materials ----------------------------------------------------------------------------------------------
/** The materials the user may see (locked below level 2), most recently read first. */
export function useMaterials(enabled = true) {
  return useQuery({ queryKey: keys.materials, queryFn: () => unwrap(api.GET("/api/materials")), enabled });
}

/** A material's chapters and where the user stopped; `version`: a preview, for its owner. */
export function useMaterial(id: number, version?: number) {
  return useQuery({
    queryKey: keys.material(id, version),
    queryFn: () =>
      unwrap(api.GET("/api/materials/{material_id}", { params: { path: { material_id: id }, query: { version } } })),
    retry: false,
  });
}

/** One chapter's text (Markdown). */
export function useChapter(id: number, key: string | undefined, version?: number) {
  return useQuery({
    queryKey: keys.chapter(id, key ?? "", version),
    queryFn: () =>
      unwrap(
        api.GET("/api/materials/{material_id}/chapters/{key}", {
          params: { path: { material_id: id, key: key ?? "" }, query: { version } },
        }),
      ),
    enabled: !!key,
    retry: false,
  });
}

/** Keep where the student stopped; the list (and Home's "Continue reading") shows it. */
export function useSavePosition(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["MaterialPosition"]) =>
      unwrap(api.PUT("/api/materials/{material_id}/position", { params: { path: { material_id: id } }, body })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keys.materials, exact: true });
      client.invalidateQueries({ queryKey: keys.material(id), exact: true });
    },
  });
}

/** The teacher's materials (admins: every one). */
export function useTeachingMaterials() {
  return useQuery({ queryKey: keys.teachingMaterials, queryFn: () => unwrap(api.GET("/api/teaching/materials")) });
}

export type MaterialUpload = { file: File; pdf?: File; title?: string; rights: boolean };

function materialForm({ file, pdf, title, rights }: MaterialUpload): FormData {
  const form = new FormData();
  form.append("file", file);
  if (pdf) form.append("pdf", pdf);
  if (title) form.append("title", title);
  form.append("rights", String(rights));
  return form;
}

/** Upload a Word document as a new material (a draft). */
export function useUploadMaterial() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (upload: MaterialUpload) =>
      unwrap(
        api.POST("/api/teaching/materials", { body: upload as never, bodySerializer: () => materialForm(upload) }),
      ),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keys.teachingMaterials });
      client.invalidateQueries({ queryKey: keys.materials });
    },
  });
}

/** Rename a material, or publish it (for good: students keep what they were given). */
export function useUpdateMaterial(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["TeachingMaterialIn"]) =>
      unwrap(api.PATCH("/api/teaching/materials/{material_id}", { params: { path: { material_id: id } }, body })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keys.teachingMaterials });
      client.invalidateQueries({ queryKey: keys.materials });
    },
  });
}

/** A material's versions, newest first; a preview not applied yet comes first. */
export function useMaterialVersions(id: number) {
  return useQuery({
    queryKey: keys.materialVersions(id),
    queryFn: () =>
      unwrap(api.GET("/api/teaching/materials/{material_id}/versions", { params: { path: { material_id: id } } })),
  });
}

/** Upload a new version of a material: a preview of what it changes, until it is applied. */
export function useUploadMaterialVersion(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (upload: MaterialUpload) =>
      unwrap(
        api.POST("/api/teaching/materials/{material_id}/versions", {
          params: { path: { material_id: id } },
          body: upload as never,
          bodySerializer: () => materialForm(upload),
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.teachingMaterials }),
  });
}

/** Apply a previewed version: students read it from now on. */
export function useApplyMaterialVersion(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (version: number) =>
      unwrap(
        api.POST("/api/teaching/materials/{material_id}/versions/{version_id}/apply", {
          params: { path: { material_id: id, version_id: version } },
        }),
      ),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keys.teachingMaterials });
      client.invalidateQueries({ queryKey: keys.materials });
    },
  });
}

/** Drop a preview that wasn't applied. */
export function useCancelMaterialVersion(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (version: number) =>
      unwrap(
        api.DELETE("/api/teaching/materials/{material_id}/versions/{version_id}", {
          params: { path: { material_id: id, version_id: version } },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.teachingMaterials }),
  });
}

/** Give a version the PDF exported from its document, or replace the one it has. */
export function useUploadMaterialPdf(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ version, file, rights }: { version: number; file: File; rights: boolean }) =>
      unwrap(
        api.POST("/api/teaching/materials/{material_id}/versions/{version_id}/pdf", {
          params: { path: { material_id: id, version_id: version } },
          body: { file } as never,
          bodySerializer: () => {
            const form = new FormData();
            form.append("file", file);
            form.append("rights", String(rights));
            return form;
          },
        }),
      ),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keys.teachingMaterials });
      client.invalidateQueries({ queryKey: keys.materials });
    },
  });
}

/** Where a version's .docx downloads from (a plain link: the session cookie goes with it). */
export const materialDocumentUrl = (id: number, version: number) =>
  `/api/teaching/materials/${id}/versions/${version}/document`;

/** A version's PDF as its teacher uploaded it (no name on it). */
export const materialVersionPdfUrl = (id: number, version: number) =>
  `/api/teaching/materials/${id}/versions/${version}/pdf`;

/** A material's PDF for the reader, with their name and e-mail on every page; `version`: a preview's. */
export const materialPdfUrl = (id: number, version?: number) =>
  `/api/materials/${id}/pdf${version ? `?version=${version}` : ""}`;
