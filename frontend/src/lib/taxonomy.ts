import { useMemo } from "react";
import { useTaxonomy } from "../api/hooks";

export type SubjectInfo = {
  id: string;
  names: Record<string, string>;
  courseNames: Record<string, string>;
  fieldNames: Record<string, string>;
};

/** subject id -> names of the subject, its course and its field (from the cached taxonomy). */
export function useSubjectIndex(): Map<string, SubjectInfo> {
  const { data } = useTaxonomy();
  return useMemo(() => {
    const index = new Map<string, SubjectInfo>();
    for (const f of data ?? [])
      for (const c of f.courses)
        for (const s of c.subjects)
          index.set(s.id, { id: s.id, names: s.names, courseNames: c.names, fieldNames: f.names });
    return index;
  }, [data]);
}
