// The end of a formula that is wider than its place fades out, so that nobody takes the visible part for all of it.
import type { Attachment } from "svelte/attachments";

export const fade: Attachment<HTMLElement> = (node) => {
  const look = () => {
    const rest = node.scrollWidth - node.clientWidth - node.scrollLeft;
    node.classList.toggle("goes-on", rest > 1);
    // What can be scrolled must be within reach of the keyboard.
    const scrolls = getComputedStyle(node).overflowX === "auto" && node.scrollWidth > node.clientWidth + 1;
    if (scrolls) node.tabIndex = 0;
    else node.removeAttribute("tabindex");
  };
  const observer = new ResizeObserver(look);
  observer.observe(node);
  if (node.firstElementChild) observer.observe(node.firstElementChild);
  node.addEventListener("scroll", look, { passive: true });
  look();
  return () => {
    observer.disconnect();
    node.removeEventListener("scroll", look);
  };
};

/** The end of a list fades into its ground while there is more below, because nothing else shows that it goes on. */
export const fadeBelow = (node: HTMLElement): (() => void) => {
  const look = () => node.classList.toggle("more-below", node.scrollHeight - node.clientHeight - node.scrollTop > 1);
  const observer = new ResizeObserver(look);
  observer.observe(node);
  for (const child of node.children) observer.observe(child);
  node.addEventListener("scroll", look, { passive: true });
  look();
  return () => {
    observer.disconnect();
    node.removeEventListener("scroll", look);
  };
};
