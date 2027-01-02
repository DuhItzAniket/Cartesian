import type { Attachment } from "svelte/attachments";

/**
 * The wheel, and a pinch on a touchpad. `zoom` gets the factor and the place of the pointer in the element. The listeners
 * must be able to stop the page from scrolling, hence `passive: false`.
 */
export function zoomGestures(zoom: (factor: number, x: number, y: number) => void, fingers: () => number): Attachment<HTMLElement> {
  return (node) => {
    let scale = 1;
    const at = (e: MouseEvent) => {
      const { left, top } = node.getBoundingClientRect();
      return [e.clientX - left, e.clientY - top] as const;
    };
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const lines = e.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1;
      // Browsers report a pinch on a touchpad as a wheel with small steps and the control key.
      const speed = e.ctrlKey ? 0.01 : 0.0015;
      const delta = Math.max(-400, Math.min(400, e.deltaY * lines));
      zoom(Math.exp(-delta * speed), ...at(e));
    };
    // Safari and WKWebView on macOS report a pinch on a touchpad by their own events. On touch
    // screens these come in addition to the pointers, which the element handles itself.
    const gestureStart = (e: Event) => {
      e.preventDefault();
      scale = 1;
    };
    const gestureChange = (e: Event) => {
      e.preventDefault();
      const gesture = e as MouseEvent & { scale: number };
      if (fingers() === 0) zoom(gesture.scale / scale, ...at(gesture));
      scale = gesture.scale;
    };
    const options = { passive: false };
    node.addEventListener("wheel", wheel, options);
    node.addEventListener("gesturestart", gestureStart, options);
    node.addEventListener("gesturechange", gestureChange, options);
    return () => {
      node.removeEventListener("wheel", wheel);
      node.removeEventListener("gesturestart", gestureStart);
      node.removeEventListener("gesturechange", gestureChange);
    };
  };
}
