import { createApp, h } from "vue";
export function mount(root, markup) {
  createApp({ render: () => h("div", { innerHTML: markup }) }).mount(root);
}
