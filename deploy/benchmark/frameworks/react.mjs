import { createElement } from "react";
import { createRoot } from "react-dom/client";
export function mount(root, markup) {
  createRoot(root).render(createElement("div", { dangerouslySetInnerHTML: { __html: markup } }));
}
