/**
 * The app's two sections, Exams (questions) and Flashcards (decks). Nothing to configure: a section exists for a
 * user when they can see content of its kind. "/" is the home page (HomePage), with both.
 */
import { useExams, type ItemType } from "../api/hooks";

export const SECTIONS: Record<ItemType, { path: string; label: string }> = {
  question: { path: "/exams", label: "Exams" },
  flashcard: { path: "/flashcards", label: "Flashcards" },
};

/** The sections this user has content in (exams first); undefined while loading. */
export function useAvailableSections(): ItemType[] | undefined {
  const { data } = useExams();
  if (!data) return undefined;
  return (["question", "flashcard"] as const).filter((t) => data.some((e) => e.item_type === t));
}
