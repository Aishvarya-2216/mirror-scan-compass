import Alpine from "alpinejs";
export function mount(root, markup) {
  Alpine.data("fixture", () => ({ markup }));
  root.setAttribute("x-data", "fixture");
  root.setAttribute("x-html", "markup");
  Alpine.start();
}
