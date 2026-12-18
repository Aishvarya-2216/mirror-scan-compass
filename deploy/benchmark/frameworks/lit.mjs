import { html, render } from "lit";
import { unsafeHTML } from "lit/directives/unsafe-html.js";
export function mount(root, markup) {
  render(html`<div>${unsafeHTML(markup)}</div>`, root);
}
