(function () {
  if (typeof window === "undefined") return;
  const reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reducedMotion) return;

  const isCoarsePointer = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;

  const pointer = {
    x: window.innerWidth * 0.5,
    y: window.innerHeight * 0.35,
    vx: 0,
    vy: 0,
    active: false,
    hoverInteractive: false,
  };

  // Spring state registry keyed by DOM element
  const springs = new WeakMap();

  function getSpring(el, defaults) {
    let s = springs.get(el);
    if (!s) {
      s = {
        x: 0,
        y: 0,
        vx: 0,
        vy: 0,
        rot: 0,
        vrot: 0,
        sx: 1,
        sy: 1,
        vsx: 0,
        vsy: 0,
        ...defaults,
      };
      springs.set(el, s);
    }
    return s;
  }

  function stepSpring(val, vel, target, stiffness, damping, dt) {
    const force = (target - val) * stiffness - vel * damping;
    const nextVel = vel + force * dt;
    const nextVal = val + nextVel * dt;
    return [nextVal, nextVel];
  }

  // Create flat Rejoy cursor companion dot (hidden until first mousemove on fine pointers)
  let follower = null;
  const followerState = { x: pointer.x, y: pointer.y, vx: 0, vy: 0, scale: 1, vscale: 0, opacity: 0 };

  function ensureFollower() {
    if (isCoarsePointer || follower) return;
    if (!document.body.dataset.rejoyCursorCompanion) return;
    follower = document.createElement("div");
    follower.id = "rejoy-cursor-follower";
    follower.setAttribute("aria-hidden", "true");
    follower.style.cssText = [
      "position:fixed",
      "top:0",
      "left:0",
      "width:14px",
      "height:14px",
      "margin:-7px 0 0 -7px",
      "border-radius:999px",
      "background:#FFC247",
      "border:2px solid #1F2A44",
      "pointer-events:none",
      "z-index:60",
      "opacity:0",
      "will-change:transform,opacity",
      "transition:opacity 180ms ease",
    ].join(";");
    document.body.appendChild(follower);
  }

  function onPointerMove(e) {
    const dx = e.clientX - pointer.x;
    const dy = e.clientY - pointer.y;
    pointer.vx = dx;
    pointer.vy = dy;
    pointer.x = e.clientX;
    pointer.y = e.clientY;
    pointer.active = true;

    const targetEl = e.target;
    pointer.hoverInteractive = Boolean(
      targetEl && targetEl.closest && targetEl.closest("button, a, select, input, textarea, [data-rejoy-character], [data-rejoy-knot]")
    );

    if (follower) {
      follower.style.opacity = "0.9";
    }
  }

  function onPointerLeave() {
    pointer.active = false;
    pointer.hoverInteractive = false;
    if (follower) {
      follower.style.opacity = "0";
    }
  }

  // Click / tap spring squish + bounce for characters & pebbles
  function bindInteractiveClicks() {
    document.addEventListener("click", (e) => {
      const charEl = e.target && e.target.closest ? e.target.closest("[data-rejoy-character]") : null;
      if (charEl) {
        const s = getSpring(charEl);
        s.vsx += 2.6;
        s.vsy -= 2.6;
        s.vy -= 140;
        s.vrot += (Math.random() > 0.5 ? 1 : -1) * 180;
        charEl.dataset.happyBurst = String(performance.now() + 550);
      }

      const knotEl = e.target && e.target.closest ? e.target.closest("[data-rejoy-knot]") : null;
      if (knotEl) {
        const s = getSpring(knotEl);
        s.vsx += 1.4;
        s.vsy -= 1.4;
        const sun = knotEl.querySelector("[data-rejoy-knot-sun]");
        if (sun) {
          const ss = getSpring(sun);
          ss.vsx += 5;
          ss.vsy += 5;
          ss.vy -= 180;
        }
      }
    });
  }

  // Natural blinking timer for characters
  function scheduleBlink(eyesEl) {
    const delay = 2800 + Math.random() * 3200;
    setTimeout(() => {
      if (!document.body.contains(eyesEl)) return;
      eyesEl.style.transformBox = "fill-box";
      eyesEl.style.transformOrigin = "center center";
      const prev = eyesEl.dataset.blinking;
      eyesEl.dataset.blinking = "1";
      setTimeout(() => {
        eyesEl.dataset.blinking = prev === "2" ? "0" : "0";
        scheduleBlink(eyesEl);
      }, 125);
    }, delay);
  }

  function initBlinkers() {
    document.querySelectorAll("[data-rejoy-eyes]").forEach((el) => {
      if (el.dataset.blinkInit) return;
      el.dataset.blinkInit = "1";
      scheduleBlink(el);
    });
  }

  let lastTime = performance.now();

  function tick(now) {
    const dt = Math.min(0.033, Math.max(0.008, (now - lastTime) / 1000));
    lastTime = now;

    // 1. Update cursor companion dot
    if (follower && pointer.active) {
      [followerState.x, followerState.vx] = stepSpring(followerState.x, followerState.vx, pointer.x + 14, 280, 24, dt);
      [followerState.y, followerState.vy] = stepSpring(followerState.y, followerState.vy, pointer.y + 14, 280, 24, dt);
      const targetScale = pointer.hoverInteractive ? 1.65 : 1;
      [followerState.scale, followerState.vscale] = stepSpring(followerState.scale, followerState.vscale, targetScale, 320, 22, dt);
      follower.style.transform = `translate3d(${followerState.x.toFixed(1)}px, ${followerState.y.toFixed(1)}px, 0) scale(${followerState.scale.toFixed(3)})`;
      follower.style.background = pointer.hoverInteractive ? "rgba(255, 194, 71, 0.25)" : "#FFC247";
    }

    // 2. Character eye tracking + body tilt + squish spring
    document.querySelectorAll("[data-rejoy-character]").forEach((charEl) => {
      const rect = charEl.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) return;

      const cx = rect.left + rect.width * 0.5;
      const cy = rect.top + rect.height * 0.5;
      const dx = pointer.x - cx;
      const dy = pointer.y - cy;
      const dist = Math.hypot(dx, dy) || 1;

      const eyes = charEl.querySelector("[data-rejoy-eyes]");
      if (eyes && !eyes.dataset.blinkInit) {
        eyes.dataset.blinkInit = "1";
        scheduleBlink(eyes);
      }

      const maxOffset = parseFloat((eyes && eyes.dataset.maxOffset) || "9");
      const reach = Math.min(1, dist / 220);
      const targetEyeX = pointer.active ? (dx / dist) * maxOffset * reach : 0;
      const targetEyeY = pointer.active ? (dy / dist) * maxOffset * reach : 0;

      if (eyes) {
        const es = getSpring(eyes);
        [es.x, es.vx] = stepSpring(es.x, es.vx, targetEyeX, 260, 20, dt);
        [es.y, es.vy] = stepSpring(es.y, es.vy, targetEyeY, 260, 20, dt);
        const blinkScaleY = eyes.dataset.blinking === "1" ? 0.14 : 1;
        eyes.style.transform = `translate(${es.x.toFixed(2)}px, ${es.y.toFixed(2)}px) scaleY(${blinkScaleY})`;
      }

      const mouth = charEl.querySelector("[data-rejoy-mouth]");
      if (mouth) {
        const ms = getSpring(mouth);
        [ms.x, ms.vx] = stepSpring(ms.x, ms.vx, targetEyeX * 0.38, 220, 20, dt);
        [ms.y, ms.vy] = stepSpring(ms.y, ms.vy, targetEyeY * 0.38, 220, 20, dt);
        mouth.style.transform = `translate(${ms.x.toFixed(2)}px, ${ms.y.toFixed(2)}px)`;
      }

      const cs = getSpring(charEl);
      const near = pointer.active && dist < 240;
      const baseTilt = parseFloat(charEl.dataset.baseTilt || "0");
      const targetRot = near ? baseTilt + (dx / 240) * 7 : baseTilt;
      const targetBodyX = near ? (dx / 240) * 4 : 0;
      const targetBodyY = near ? (dy / 240) * 4 : 0;

      [cs.x, cs.vx] = stepSpring(cs.x, cs.vx, targetBodyX, 180, 18, dt);
      [cs.y, cs.vy] = stepSpring(cs.y, cs.vy, targetBodyY, 180, 18, dt);
      [cs.rot, cs.vrot] = stepSpring(cs.rot, cs.vrot, targetRot, 180, 16, dt);
      [cs.sx, cs.vsx] = stepSpring(cs.sx, cs.vsx, 1, 280, 16, dt);
      [cs.sy, cs.vsy] = stepSpring(cs.sy, cs.vsy, 1, 280, 16, dt);

      charEl.style.transform = `translate3d(${cs.x.toFixed(2)}px, ${cs.y.toFixed(2)}px, 0) rotate(${cs.rot.toFixed(2)}deg) scale(${cs.sx.toFixed(3)}, ${cs.sy.toFixed(3)})`;
    });

    // 3. Floating decorative Rejoy shapes (Pebble, Petal, Arch, Orb)
    document.querySelectorAll("[data-rejoy-float]").forEach((el) => {
      const rect = el.getBoundingClientRect();
      if (rect.width === 0) return;
      const cx = rect.left + rect.width * 0.5;
      const cy = rect.top + rect.height * 0.5;
      const dx = pointer.x - cx;
      const dy = pointer.y - cy;
      const dist = Math.hypot(dx, dy) || 1;
      const radius = parseFloat(el.dataset.floatRadius || "220");
      const strength = parseFloat(el.dataset.floatStrength || "16");
      const mode = el.dataset.floatMode === "attract" ? 1 : -1;

      let tx = 0;
      let ty = 0;
      let trot = parseFloat(el.dataset.baseTilt || "0");
      if (pointer.active && dist < radius) {
        const factor = Math.pow(1 - dist / radius, 1.4);
        tx = (dx / dist) * strength * factor * mode;
        ty = (dy / dist) * strength * factor * mode;
        trot += (dx / radius) * 14 * mode;
      }

      const s = getSpring(el);
      [s.x, s.vx] = stepSpring(s.x, s.vx, tx, 170, 15, dt);
      [s.y, s.vy] = stepSpring(s.y, s.vy, ty, 170, 15, dt);
      [s.rot, s.vrot] = stepSpring(s.rot, s.vrot, trot, 150, 14, dt);
      el.style.transform = `translate3d(${s.x.toFixed(2)}px, ${s.y.toFixed(2)}px, 0) rotate(${s.rot.toFixed(2)}deg)`;
    });

    // 4. Magnetic hover elements (pebble badges, user cards, interactive sun dot)
    document.querySelectorAll("[data-rejoy-magnet]").forEach((el) => {
      const rect = el.getBoundingClientRect();
      if (rect.width === 0) return;
      const cx = rect.left + rect.width * 0.5;
      const cy = rect.top + rect.height * 0.5;
      const dx = pointer.x - cx;
      const dy = pointer.y - cy;
      const inside =
        pointer.active &&
        pointer.x >= rect.left - 18 &&
        pointer.x <= rect.right + 18 &&
        pointer.y >= rect.top - 18 &&
        pointer.y <= rect.bottom + 18;

      const strength = parseFloat(el.dataset.magnetStrength || "6");
      const tx = inside ? Math.max(-strength, Math.min(strength, (dx / (rect.width * 0.5)) * strength)) : 0;
      const ty = inside ? Math.max(-strength, Math.min(strength, (dy / (rect.height * 0.5)) * strength)) : 0;

      const s = getSpring(el);
      [s.x, s.vx] = stepSpring(s.x, s.vx, tx, 240, 18, dt);
      [s.y, s.vy] = stepSpring(s.y, s.vy, ty, 240, 18, dt);
      el.style.transform = `translate3d(${s.x.toFixed(2)}px, ${s.y.toFixed(2)}px, 0)`;
    });

    // 5. Knot -> Loop -> Sun interactive arc
    document.querySelectorAll("[data-rejoy-knot]").forEach((knotEl) => {
      const sun = knotEl.querySelector("[data-rejoy-knot-sun]");
      const rect = knotEl.getBoundingClientRect();
      if (rect.width === 0) return;
      const cx = rect.left + rect.width * 0.5;
      const cy = rect.top + rect.height * 0.5;
      const dx = pointer.x - cx;
      const dy = pointer.y - cy;
      const dist = Math.hypot(dx, dy) || 1;
      const near = pointer.active && dist < 260;

      const ks = getSpring(knotEl);
      [ks.sx, ks.vsx] = stepSpring(ks.sx, ks.vsx, 1, 240, 14, dt);
      [ks.sy, ks.vsy] = stepSpring(ks.sy, ks.vsy, 1, 240, 14, dt);
      knotEl.style.transform = `scale(${ks.sx.toFixed(3)}, ${ks.sy.toFixed(3)})`;

      if (sun) {
        const ss = getSpring(sun);
        const tx = near ? Math.max(-10, Math.min(10, (dx / 260) * 10)) : 0;
        const ty = near ? Math.max(-10, Math.min(10, (dy / 260) * 10)) : 0;
        [ss.x, ss.vx] = stepSpring(ss.x, ss.vx, tx, 210, 15, dt);
        [ss.y, ss.vy] = stepSpring(ss.y, ss.vy, ty, 210, 15, dt);
        [ss.sx, ss.vsx] = stepSpring(ss.sx, ss.vsx, near ? 1.12 : 1, 240, 14, dt);
        [ss.sy, ss.vsy] = stepSpring(ss.sy, ss.vsy, near ? 1.12 : 1, 240, 14, dt);
        sun.style.transformOrigin = "336px 36px";
        sun.style.transform = `translate(${ss.x.toFixed(2)}px, ${ss.y.toFixed(2)}px) scale(${ss.sx.toFixed(3)}, ${ss.sy.toFixed(3)})`;
      }
    });

    requestAnimationFrame(tick);
  }

  document.addEventListener("DOMContentLoaded", () => {
    ensureFollower();
    initBlinkers();
    bindInteractiveClicks();
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    document.addEventListener("mouseleave", onPointerLeave, { passive: true });
    requestAnimationFrame(tick);
  });
})();
