/**
 * An icon from Lucide (`lucide-react`; ROADMAP, "The top bar"), the app's one icon set. Always beside a text that
 * says the same, so it's hidden from screen readers; drawn in the text's color (`currentColor`), so dark mode and
 * every brand's palette keep their contrast; one size and stroke across the app, set here.
 */
import type { LucideIcon } from "lucide-react";

export function Icon({ icon: Glyph }: { icon: LucideIcon }) {
  return <Glyph className="icon" size={18} strokeWidth={2} aria-hidden="true" focusable="false" />;
}
