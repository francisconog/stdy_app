/** Renders question content: Markdown + GFM tables + LaTeX via KaTeX ($...$ inline, $$...$$ display), and a few
 *  color/highlight/underline tags (rehypeInlineStyles).
 *  Table cells may hold several lines (CELL_BREAK); an all-empty header row is not shown. */
import "katex/dist/katex.min.css";
import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { isBlank, prepareMarkdown, rehypeInlineStyles, withCellBreaks } from "../lib/markdown";

const remarkPlugins = [remarkGfm, remarkMath];
// throwOnError: false shows a bad formula in red instead of breaking the whole question
// rehypeInlineStyles: colors, highlights and underlines from Anki decks (the only HTML rendered)
const rehypePlugins: Parameters<typeof ReactMarkdown>[0]["rehypePlugins"] = [
  rehypeInlineStyles,
  [rehypeKatex, { throwOnError: false, strict: "ignore" }],
];

export function Markdown({ children, className }: { children: string; className?: string }) {
  return (
    <div className={["markdown", className].filter(Boolean).join(" ")}>
      <ReactMarkdown
        remarkPlugins={remarkPlugins}
        rehypePlugins={rehypePlugins}
        components={{
          img: (props) => <img {...props} loading="lazy" />,
          thead: ({ node, ...props }) => (node && isBlank(node) ? null : <thead {...props} />),
          th: ({ node: _, children, ...props }) => <th {...props}>{withCellBreaks(children)}</th>,
          td: ({ node: _, children, ...props }) => <td {...props}>{withCellBreaks(children)}</td>,
        }}
      >
        {prepareMarkdown(children)}
      </ReactMarkdown>
    </div>
  );
}
