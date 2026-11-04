/** TanStack Query hooks: one per endpoint the UI uses. Query keys are listed here so invalidation stays in sync. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, unwrap, type Schemas } from "./client";

export const keys = {
  me: ["me"] as const,
  taxonomy: (type?: ItemType) => ["taxonomy", type ?? "all"] as const,
  decks: ["decks"] as const,
  exams: ["exams"] as const,
  questions: (filters: QuestionFilters) => ["questions", filters] as const,
  question: (uid: string) => ["question", uid] as const,
  explanation: (uid: string) => ["question", uid, "explanation"] as const,
  overview: (filters: QuestionFilters) => ["overview", filters] as const,
  session: (id: number) => ["session", id] as const,
  sessionNext: (id: number) => ["session", id, "next"] as const,
};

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

export const FILTER_KEYS = ["board", "exam", "edition", "field", "course", "subject", "status", "q"] as const;

/** The logged-in user, or null when logged out (a 401 is not an error here). */
export function useMe() {
  return useQuery({
    queryKey: keys.me,
    queryFn: async (): Promise<Schemas["Me"] | null> => {
      try {
        return await unwrap(api.GET("/api/auth/me"));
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
    onSuccess: (me) => client.setQueryData(keys.me, me),
  });
}

export function useLogout() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/auth/logout")),
    onSettled: () => {
      client.clear(); // nothing from the previous user stays cached
      client.setQueryData(keys.me, null);
    },
  });
}

/** The taxonomy; with `type`, its counts are of that kind of content only. */
export function useTaxonomy(type?: ItemType) {
  return useQuery({
    queryKey: keys.taxonomy(type),
    queryFn: () => unwrap(api.GET("/api/taxonomy", { params: { query: { type } } })),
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

/** Answer a question: records the attempt; a wrong answer reviews the subject at once (Again), a right one
 * returns the rating options to choose from (useRate). */
export function useAnswer(uid: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["AttemptIn"]) =>
      unwrap(api.POST("/api/questions/{uid}/attempts", { params: { path: { uid } }, body })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["questions"] }); // seen/correct markers in lists
      client.invalidateQueries({ queryKey: keys.question(uid) }); // the record shown on the page
      client.invalidateQueries({ queryKey: ["overview"] });
    },
  });
}

/** Rate an answer (1 Again = repeat soon, 2 Hard, 3 Good, 4 Easy): reviews the subject's FSRS card and puts the
 * question in or out of the repeat queue. */
export function useRate(uid: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ attemptId, rating }: { attemptId: number; rating: number }) =>
      unwrap(api.POST("/api/attempts/{attempt_id}/rating", { params: { path: { attempt_id: attemptId } }, body: { rating } })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["overview"] });
      client.invalidateQueries({ queryKey: ["questions"] }); // status=repeat lists
      client.invalidateQueries({ queryKey: keys.question(uid), exact: true }); // the "in repeat queue" tag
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

/** What a study session with these filters would draw from (questions, new, due subjects, repeat queue). */
export function useOverview(filters: QuestionFilters) {
  return useQuery({
    queryKey: keys.overview(filters),
    queryFn: () => unwrap(api.GET("/api/study/overview", { params: { query: filters } })),
    placeholderData: keepPreviousData,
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

/** The question the session serves now. Only refreshed on purpose (after answering or skipping). */
export function useSessionNext(id: number) {
  return useQuery({
    queryKey: keys.sessionNext(id),
    queryFn: () => unwrap(api.GET("/api/study/sessions/{session_id}/next", { params: { path: { session_id: id } } })),
    staleTime: Infinity,
  });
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
