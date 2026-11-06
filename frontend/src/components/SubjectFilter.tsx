/** Field > course > subject selects with item counts, shared by the Exams section and a flashcard deck's
 * browse view. Only levels with something in them are offered; a level with a single choice (a deck of one
 * course) needs no select of its own. */
import { useMemo } from "react";
import type { Schemas } from "../api/client";
import { useName, useT } from "../lib/lang";

type FieldNode = Schemas["FieldNode"];
export type SubjectKey = "field" | "course" | "subject";

/** The taxonomy with each level's item count, keeping only what has items, plus the `selected` ids (so a
 * selection that has nothing in another exam still shows, with 0, instead of looking like "All"). */
export function countedTaxonomy(
  taxonomy: FieldNode[],
  selected: (string | undefined)[] = [],
) {
  const keep = (id: string, count: number) =>
    count > 0 || selected.includes(id);
  return taxonomy
    .map((f) => {
      const courses = f.courses
        .map((c) => ({
          ...c,
          subjects: c.subjects.filter((s) => keep(s.id, s.question_count)),
        }))
        .map((c) => ({
          ...c,
          count: c.subjects.reduce((n, s) => n + s.question_count, 0),
        }))
        .filter((c) => keep(c.id, c.subjects.length));
      return { ...f, courses, count: courses.reduce((n, c) => n + c.count, 0) };
    })
    .filter((f) => keep(f.id, f.courses.length));
}

export function SubjectFilter({
  taxonomy,
  field: fieldId,
  course: courseId,
  subject,
  onChange,
}: {
  taxonomy: FieldNode[] | undefined;
  field?: string;
  course?: string;
  subject?: string;
  onChange: (key: SubjectKey, value: string) => void;
}) {
  const name = useName();
  const t = useT().filters;
  const fields = useMemo(
    () => countedTaxonomy(taxonomy ?? [], [fieldId, courseId, subject]),
    [taxonomy, fieldId, courseId, subject],
  );
  const single = fields.length === 1 ? fields[0] : undefined;
  // a link may name only the subject or course (Home's weak spots): find the levels above it
  const hasCourse = (c: { id: string; subjects: { id: string }[] }) =>
    courseId ? c.id === courseId : c.subjects.some((s) => s.id === subject);
  const field =
    fields.find((f) => f.id === fieldId) ??
    fields.find((f) => f.courses.some(hasCourse)) ??
    single;
  const onlyCourse = field?.courses.length === 1 ? field.courses[0] : undefined;
  const course = field?.courses.find(hasCourse) ?? onlyCourse;

  return (
    <>
      {!single && (
        <select
          value={field?.id ?? ""}
          onChange={(e) => onChange("field", e.target.value)}
          aria-label={t.field}
        >
          <option value="">{t.allFields}</option>
          {fields.map((f) => (
            <option key={f.id} value={f.id}>
              {name(f.names)} ({f.count})
            </option>
          ))}
        </select>
      )}
      {!onlyCourse && (
        <select
          value={course?.id ?? ""}
          onChange={(e) => onChange("course", e.target.value)}
          disabled={!field}
          aria-label={t.course}
        >
          <option value="">{t.allCourses}</option>
          {field?.courses.map((c) => (
            <option key={c.id} value={c.id}>
              {name(c.names)} ({c.count})
            </option>
          ))}
        </select>
      )}
      <select
        value={subject ?? ""}
        onChange={(e) => onChange("subject", e.target.value)}
        disabled={!course}
        aria-label={t.subject}
      >
        <option value="">{t.allSubjects}</option>
        {course?.subjects.map((s) => (
          <option key={s.id} value={s.id}>
            {name(s.names)} ({s.question_count})
          </option>
        ))}
      </select>
    </>
  );
}
