import { useRef } from 'react';
import type { PointerEvent, MouseEvent } from 'react';

/** Hold a finger on an element (about half a second) -> `cb`. Right click does the same on a computer.
 *  Use:  const lp = useLongPress();   <tr {...lp(() => openMenu(row))}>   */
export function useLongPress(ms = 550) {
  const st = useRef({ timer: 0 as unknown as ReturnType<typeof setTimeout> | 0, x: 0, y: 0, fired: 0 });
  const stop = () => { if (st.current.timer) clearTimeout(st.current.timer); st.current.timer = 0; };
  return (cb: () => void) => ({
    className: 'pressable',
    onPointerDown: (e: PointerEvent) => {
      if (e.pointerType === 'mouse') return;
      st.current.x = e.clientX; st.current.y = e.clientY; stop();
      st.current.timer = setTimeout(() => { st.current.timer = 0; st.current.fired = Date.now(); navigator.vibrate?.(15); cb(); }, ms);
    },
    onPointerMove: (e: PointerEvent) => { if (st.current.timer && Math.hypot(e.clientX - st.current.x, e.clientY - st.current.y) > 10) stop(); },
    onPointerUp: stop, onPointerCancel: stop, onPointerLeave: stop,
    onContextMenu: (e: MouseEvent) => { e.preventDefault(); if (Date.now() - st.current.fired > 1500) cb(); },   // right click; the phone's own long-press event arrives right after ours and is ignored
    onClickCapture: (e: MouseEvent) => { if (Date.now() - st.current.fired < 700) { e.stopPropagation(); e.preventDefault(); } },   // no "tap" after a hold
  });
}
