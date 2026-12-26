// The flow in the artery: runs unless the visitor asked for less motion, and can always be stopped.
const root = document.documentElement, button = document.querySelector(".still");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const set = (on) => {
  root.classList.toggle("moving", on);
  button.querySelector("span").textContent = on ? "Pause the flow" : "Start the flow";
  button.querySelector("use").setAttribute("href", `icons.svg#${on ? "pause" : "play"}`);
};
const follow = () => { button.hidden = calm.matches; set(!calm.matches && localStorage.getItem("flow") !== "off"); };
button.addEventListener("click", () => {
  const on = !root.classList.contains("moving");
  localStorage.setItem("flow", on ? "on" : "off");
  set(on);
});
calm.addEventListener("change", follow);
follow();
