import { h, render } from "preact";
export function mount(root, markup) {
  const container = h("div", {
    ref: (el) => {
      if (el) {
        const parsed = new DOMParser().parseFromString(markup, "text/html");
        el.replaceChildren(...Array.from(parsed.body.childNodes));
      }
    },
  });
  render(container, root);
}
