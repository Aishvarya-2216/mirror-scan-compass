import { createElement, useRef, useEffect } from "react";
import { createRoot } from "react-dom/client";
export function mount(root, markup) {
  function Component() {
    const ref = useRef(null);
    useEffect(() => {
      if (ref.current) {
        const parsed = new DOMParser().parseFromString(markup, "text/html");
        ref.current.replaceChildren(...Array.from(parsed.body.childNodes));
      }
    }, [markup]);
    return createElement("div", { ref });
  }
  createRoot(root).render(createElement(Component));
}
