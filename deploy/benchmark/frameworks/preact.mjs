import { h, render } from "preact";
export function mount(root, markup) {
  render(h("div", { dangerouslySetInnerHTML: { __html: markup } }), root);
}
