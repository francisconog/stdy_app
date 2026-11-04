/**
 * The app's two sections, Exams (questions) and Flashcards (decks). Nothing to configure: a section exists for a
 * user when they can see content of its kind, and "/" opens the one they used last (or the only one they have).
 */
import { useEffect } from "react";
import { useExams, type ItemType } from "../api/hooks";

export const SECTIONS: Record<ItemType, { path: string; label: string }> = {
  question: { path: "/exams", label: "Exams" },
  flashcard: { path: "/flashcards", label: "Flashcards" },
};

const STORAGE_KEY = "stdy.section";

/** The sections this user has content in (exams first); undefined while loading. */
export function useAvailableSections(): ItemType[] | undefined {
  const { data } = useExams();
  if (!data) return undefined;
  return (["question", "flashcard"] as const).filter((t) => data.some((e) => e.item_type === t));
}

export function lastSection(): ItemType | null {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    return value === "question" || value === "flashcard" ? value : null;
  } catch {
    return null; // storage blocked (private window): fine, fall back to the first section
  }
}

/** Remember the section being looked at, for the next visit to "/". */
export function useRememberSection(type: ItemType) {
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, type);
    } catch {
      // storage blocked: nothing to remember
    }
  }, [type]);
}

/** Where "/" goes: the last section used if the user still has it, else the first one they have. */
export function homeSection(available: ItemType[]): ItemType | null {
  const last = lastSection();
  return last && available.includes(last) ? last : (available[0] ?? null);
}
