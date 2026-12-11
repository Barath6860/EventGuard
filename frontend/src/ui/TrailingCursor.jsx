import React, { useEffect, useRef } from "react";

const NATIVE = "input, textarea, [contenteditable], [data-native-cursor], :disabled, dialog";

export default function TrailingCursor({ enabled, layoutKey }) {
  const canvasRef = useRef(null);
  useEffect(() => {
    const fine = matchMedia("(hover: hover) and (pointer: fine)");
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    const canvas = canvasRef.current;
    const context = canvas?.getContext("2d");
    if (!context || !enabled) return undefined;

    const root = document.documentElement;
    const target = { x: 0, y: 0 };
    const ring = { x: 0, y: 0 };
    let active = false;
    let frame = 0;
    let scale = 1;

    function clear() {
      context.clearRect(0, 0, canvas.width / scale, canvas.height / scale);
    }

    function hide() {
      active = false;
      cancelAnimationFrame(frame);
      frame = 0;
      delete root.dataset.enhancedPointer;
      clear();
    }

    function resize() {
      scale = Math.min(devicePixelRatio || 1, 1.75);
      canvas.width = Math.round(innerWidth * scale);
      canvas.height = Math.round(innerHeight * scale);
      context.setTransform(scale, 0, 0, scale, 0, 0);
      if (active && !frame) frame = requestAnimationFrame(render);
    }

    function render() {
      frame = 0;
      const dx = target.x - ring.x;
      const dy = target.y - ring.y;
      const moving = Math.hypot(dx, dy) > .35;
      // Move partway each frame, then settle exactly on the dot.
      ring.x = moving ? ring.x + dx * .22 : target.x;
      ring.y = moving ? ring.y + dy * .22 : target.y;
      clear();

      context.strokeStyle = "rgba(163, 185, 153, .86)";
      context.lineWidth = 1.6;
      context.beginPath();
      context.arc(ring.x, ring.y, 21.5, 0, 2 * Math.PI);
      context.stroke();

      context.fillStyle = "#b9d0a9";
      context.beginPath();
      context.arc(target.x, target.y, 3, 0, 2 * Math.PI);
      context.fill();

      root.dataset.enhancedPointer = "active";
      if (moving) frame = requestAnimationFrame(render);
    }

    function move(event) {
      if (!fine.matches || reduced.matches || document.hidden || event.pointerType !== "mouse" ||
          event.target.closest?.(NATIVE)) { hide(); return; }
      target.x = event.clientX;
      target.y = event.clientY;
      if (!active) Object.assign(ring, target);
      active = true;
      if (!frame) frame = requestAnimationFrame(render);
    }

    function leave(event) { if (!event.relatedTarget) hide(); }
    function key(event) { if (event.key === "Tab" || event.key === "Escape") hide(); }

    resize();
    addEventListener("resize", resize);
    addEventListener("pointermove", move, { passive: true });
    addEventListener("pointerout", leave);
    addEventListener("blur", hide);
    addEventListener("keydown", key);
    document.addEventListener("visibilitychange", hide);
    fine.addEventListener("change", hide);
    reduced.addEventListener("change", hide);
    return () => {
      hide();
      removeEventListener("resize", resize);
      removeEventListener("pointermove", move);
      removeEventListener("pointerout", leave);
      removeEventListener("blur", hide);
      removeEventListener("keydown", key);
      document.removeEventListener("visibilitychange", hide);
      fine.removeEventListener("change", hide);
      reduced.removeEventListener("change", hide);
    };
  }, [enabled, layoutKey]);
  return <canvas className="trailing-cursor" aria-hidden="true" ref={canvasRef} />;
}
