import { useEffect, useRef, useState } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";

interface PreloaderProps {
  onComplete: () => void;
}

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

export function Preloader({ onComplete }: PreloaderProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const counterRef = useRef<HTMLSpanElement>(null);
  const [done, setDone] = useState<boolean>(() => prefersReducedMotion());

  useEffect(() => {
    if (done) {
      onComplete();
    }
  }, [done, onComplete]);

  useGSAP(
    () => {
      if (done) return;

      const obj = { val: 0 };
      const tl = gsap.timeline({
        onComplete: () => {
          setDone(true);
        },
      });

      tl.to(obj, {
        val: 100,
        duration: 0.9,
        ease: "power3.out",
        onUpdate: () => {
          if (counterRef.current) {
            counterRef.current.textContent = String(Math.round(obj.val)).padStart(
              2,
              "0"
            );
          }
        },
      }).to(containerRef.current, {
        clipPath: "inset(0 0 100% 0)",
        duration: 0.8,
        ease: "power4.inOut",
      });
    },
    { scope: containerRef, dependencies: [done] }
  );

  if (done) return null;

  return (
    <div
      ref={containerRef}
      style={{ clipPath: "inset(0 0 0% 0)" }}
      className="pointer-events-none select-none fixed inset-0 z-[120] flex flex-col justify-between bg-[#111111] px-6 py-8 text-[#F5F4F0] md:px-14 md:py-12"
      aria-hidden="true"
    >
      <div className="flex items-center justify-between">
        <span className="font-mono-hud text-[11px] uppercase tracking-[0.16em] text-[#F5F4F0]/60">
          VERITEXT AI // FORENSICS ENGINE
        </span>
        <span className="font-mono-hud text-[11px] uppercase tracking-[0.16em] text-[#007A4D]">
          CUDA GPU READY
        </span>
      </div>

      <div className="flex items-end justify-between border-t border-[#F5F4F0]/15 pt-6">
        <span className="font-mono-hud text-xs uppercase tracking-[0.14em] text-[#F5F4F0]/60">
          HYBRID V4 · 8 MODELS EN / VI · 11/11 GATES
        </span>
        <span
          ref={counterRef}
          className="font-mono-hud text-[clamp(3.2rem,9vw,7rem)] font-semibold leading-none tracking-tight text-[#F5F4F0]"
        >
          00
        </span>
      </div>
    </div>
  );
}
