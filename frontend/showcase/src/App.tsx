import { useCallback, useEffect, useRef, useState } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import Lenis from "lenis";
import { ArrowUpRight, ShieldCheck, MoveHorizontal } from "lucide-react";
import { CONTENT, Lang } from "./data/content";
import { ProductCenterpiece } from "./components/ProductCenterpiece";
import { MagneticLink } from "./components/MagneticLink";
import { Preloader } from "./components/Preloader";

gsap.registerPlugin(ScrollTrigger, useGSAP);

export default function App() {
  const [lang, setLang] = useState<Lang>("vi");
  const [previewLang, setPreviewLang] = useState<Lang>("vi");
  const [preloaderDone, setPreloaderDone] = useState<boolean>(false);

  const rootRef = useRef<HTMLDivElement>(null);
  const lenisRef = useRef<Lenis | null>(null);
  const compareStageRef = useRef<HTMLDivElement>(null);
  const compareValRef = useRef<HTMLSpanElement>(null);
  const compareInputRef = useRef<HTMLInputElement>(null);
  const userDraggedCompare = useRef<boolean>(false);

  const t = CONTENT[lang];
  const previewContent = CONTENT[previewLang];

  const setComparePosDOM = useCallback((pct: number) => {
    const clamped = Math.max(8, Math.min(92, Math.round(pct)));
    if (compareStageRef.current) {
      compareStageRef.current.style.setProperty("--compare-pos", `${clamped}%`);
    }
    if (compareValRef.current) {
      compareValRef.current.textContent = `${clamped}%`;
    }
    if (compareInputRef.current && !userDraggedCompare.current) {
      compareInputRef.current.value = String(clamped);
    }
  }, []);

  const handlePreloaderComplete = useCallback(() => {
    setPreloaderDone(true);
  }, []);

  // Sync Lenis smooth scroll with GSAP ticker (locked until Preloader finishes)
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }

    const lenis = new Lenis({
      lerp: 0.075,
      smoothWheel: true,
    });
    lenisRef.current = lenis;
    lenis.stop();

    lenis.on("scroll", ScrollTrigger.update);

    const tick = (time: number) => {
      lenis.raf(time * 1000);
    };

    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);

    document.fonts?.ready.then(() => {
      ScrollTrigger.refresh();
    });

    return () => {
      gsap.ticker.remove(tick);
      lenis.destroy();
      lenisRef.current = null;
    };
  }, []);

  // Unlock Lenis once Preloader completes
  useEffect(() => {
    if (preloaderDone && lenisRef.current) {
      lenisRef.current.start();
    }
  }, [preloaderDone]);

  // Refresh ScrollTrigger when language or preview sample tab height changes
  useEffect(() => {
    document.documentElement.lang = lang;
    const id = requestAnimationFrame(() => {
      ScrollTrigger.refresh();
    });
    return () => cancelAnimationFrame(id);
  }, [lang, previewLang]);

  // 1. Hero Entrance Reveal (initial state set while preloader covers viewport -> zero flash)
  useGSAP(
    () => {
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      if (!preloaderDone) {
        gsap.set(".hero-reveal-line", { yPercent: 110 });
        gsap.set(".hero-zoom-target", { scale: 1.05 });
        return;
      }

      gsap.to(".hero-reveal-line", {
        yPercent: 0,
        duration: 1.05,
        stagger: 0.07,
        ease: "power4.out",
        clearProps: "transform",
      });

      gsap.to(".hero-zoom-target", {
        scale: 1,
        duration: 1.2,
        ease: "power4.out",
        clearProps: "transform",
      });
    },
    { scope: rootRef, dependencies: [preloaderDone] }
  );

  // 2. Scroll Choreography (mounted once — zero re-init flash on Preloader done)
  useGSAP(
    () => {
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        return;
      }

      const mm = gsap.matchMedia();

      // Clip-Path Cinema Expand & Sticky Stacking Cards (Desktop >= 768px only)
      mm.add("(min-width: 768px)", () => {
        gsap.fromTo(
          "#product-expand-frame",
          {
            clipPath: "inset(4% 6% 4% 6% round 24px)",
            scale: 0.96,
          },
          {
            clipPath: "inset(0% 0% 0% 0% round 14px)",
            scale: 1,
            ease: "power2.out",
            scrollTrigger: {
              trigger: "#hero-expand",
              start: "top 12%",
              end: "+=95%",
              pin: true,
              scrub: 1,
              anticipatePin: 1,
            },
          }
        );

        const cards = gsap.utils.toArray<HTMLElement>(".stack-card-sticky");
        cards.forEach((card, idx) => {
          if (idx === cards.length - 1) return;
          const nextCard = cards[idx + 1];
          gsap.to(card, {
            scale: 0.92,
            filter: "brightness(0.45)",
            ease: "none",
            scrollTrigger: {
              trigger: nextCard,
              start: "top 85%",
              end: "top 15%",
              scrub: true,
            },
          });
        });
      });

      // Before / After scroll-assisted sweep (direct CSS variable — 0 React re-renders)
      const sweepObj = { pos: 28 };
      gsap.to(sweepObj, {
        pos: 66,
        ease: "none",
        scrollTrigger: {
          trigger: "#anti-bypass-section",
          start: "top 75%",
          end: "bottom 45%",
          scrub: 0.8,
        },
        onUpdate: () => {
          if (!userDraggedCompare.current) {
            setComparePosDOM(sweepObj.pos);
          }
        },
      });

      // Empirical Metrics Counter (once: true)
      const statEls = gsap.utils.toArray<HTMLElement>(".metric-counter");
      statEls.forEach((el) => {
        const targetVal = parseFloat(el.dataset.target || "0");
        const decimals = parseInt(el.dataset.decimals || "0", 10);
        const counter = { val: 0 };

        gsap.to(counter, {
          val: targetVal,
          duration: 1.4,
          ease: "power3.out",
          scrollTrigger: {
            trigger: "#metrics-section",
            start: "top 80%",
            once: true,
          },
          onUpdate: () => {
            el.textContent = counter.val.toFixed(decimals);
          },
        });
      });

      gsap.fromTo(
        ".metric-divider",
        { scaleX: 0, transformOrigin: "left center" },
        {
          scaleX: 1,
          duration: 0.9,
          stagger: 0.08,
          ease: "power4.out",
          scrollTrigger: {
            trigger: "#metrics-section",
            start: "top 82%",
            once: true,
          },
        }
      );

      return () => mm.revert();
    },
    { scope: rootRef }
  );

  const handleLangToggle = useCallback((nextLang: Lang) => {
    setLang(nextLang);
    setPreviewLang(nextLang);
  }, []);

  return (
    <div
      ref={rootRef}
      className="relative min-h-screen bg-[#F5F4F0] text-[#111111]"
    >
      <Preloader onComplete={handlePreloaderComplete} />

      {/* Lightweight Cached Paper Grain Overlay */}
      <div className="paper-grain" aria-hidden="true" />

      {/* Fixed Top Editorial HUD Frame */}
      <header className="fixed top-0 left-0 right-0 z-50 flex items-center justify-between gap-2 border-b border-[#111111]/8 bg-[#F5F4F0]/85 px-4 py-3.5 backdrop-blur-md md:px-10 md:py-5">
        <a
          href="/"
          className="flex items-center gap-2 hud-label whitespace-nowrap hover:opacity-100 transition-opacity"
        >
          <span className="inline-block h-2 w-2 shrink-0 rounded-full bg-[#007A4D]" />
          <span className="hidden sm:inline">{t.hud.topLeft}</span>
          <span className="sm:hidden">{t.hud.topLeftShort}</span>
        </a>

        <span className="hidden lg:block hud-label whitespace-nowrap">
          {t.hud.topCenter}
        </span>

        <div className="flex items-center gap-2 sm:gap-3 shrink-0">
          <div
            className="flex items-center rounded-full border border-[#111111]/15 bg-[#F5F4F0] p-0.5"
            role="group"
            aria-label="Language switcher"
          >
            <button
              type="button"
              aria-pressed={lang === "vi"}
              onClick={() => handleLangToggle("vi")}
              className={`font-mono-hud px-2.5 py-1 text-[11px] font-semibold tracking-wider rounded-full transition-colors cursor-pointer ${
                lang === "vi"
                  ? "bg-[#111111] text-[#F5F4F0]"
                  : "text-[#666660] hover:text-[#111111]"
              }`}
            >
              VI
            </button>
            <button
              type="button"
              aria-pressed={lang === "en"}
              onClick={() => handleLangToggle("en")}
              className={`font-mono-hud px-2.5 py-1 text-[11px] font-semibold tracking-wider rounded-full transition-colors cursor-pointer ${
                lang === "en"
                  ? "bg-[#111111] text-[#F5F4F0]"
                  : "text-[#666660] hover:text-[#111111]"
              }`}
            >
              EN
            </button>
          </div>

          <MagneticLink
            href="/workspace"
            className="font-mono-hud inline-flex items-center gap-1.5 whitespace-nowrap rounded-full bg-[#111111] px-3.5 py-2 text-[10px] sm:px-4 sm:text-[11px] font-medium uppercase tracking-[0.08em] text-[#F5F4F0] hover:bg-[#007A4D] transition-colors"
          >
            <span className="hidden sm:inline">{t.hud.openWorkspace}</span>
            <span className="sm:hidden">{t.hud.openWorkspaceShort}</span>
            <ArrowUpRight className="h-3.5 w-3.5 shrink-0" />
          </MagneticLink>
        </div>
      </header>

      {/* SECTION 0: EDITORIAL HERO */}
      <main>
        <section className="hero-zoom-target relative flex min-h-[82vh] flex-col justify-end px-6 pt-32 pb-16 md:px-14 lg:px-20">
          <div className="mx-auto w-full max-w-[1380px]">
            <p className="font-mono-hud mb-6 text-xs uppercase tracking-[0.16em] text-[#666660]">
              {t.hero.eyebrow}
            </p>

            <h1 className="text-[clamp(2.6rem,8vw,8rem)] font-extrabold leading-[1.08] tracking-[-0.04em] text-[#111111]">
              {t.hero.h1Lines.map((line, i) => (
                <span key={i} className="reveal-mask pt-[0.08em] -mt-[0.08em]">
                  <span className="reveal-line hero-reveal-line">{line}</span>
                </span>
              ))}
            </h1>

            <div className="mt-10 flex flex-col gap-6 border-t border-[#111111]/12 pt-8 md:flex-row md:items-end md:justify-between">
              <p className="max-w-xl text-base leading-relaxed text-[#666660] md:text-lg">
                {t.hero.sub}
              </p>

              <div className="flex flex-wrap items-center gap-3">
                <MagneticLink
                  href="/workspace"
                  className="inline-flex items-center gap-2 rounded-full bg-[#111111] px-7 py-3.5 text-sm font-semibold text-[#F5F4F0] hover:bg-[#007A4D] transition-colors"
                >
                  <span>{t.hero.ctaPrimary}</span>
                  <ArrowUpRight className="h-4 w-4" />
                </MagneticLink>

                <MagneticLink
                  href="/workspace?action=verify"
                  strength={0.2}
                  className="inline-flex items-center gap-2 rounded-full border border-[#111111]/20 px-6 py-3.5 text-sm font-medium text-[#111111] hover:border-[#111111] transition-colors"
                >
                  <ShieldCheck className="h-4 w-4 text-[#007A4D]" />
                  <span>{t.hero.ctaSecondary}</span>
                </MagneticLink>
              </div>
            </div>

            <div className="mt-10 hidden md:flex items-center justify-between">
              <span className="hud-label">{t.hud.bottomLeft}</span>
              <span className="hud-label">{t.hud.bottomRight}</span>
            </div>
          </div>
        </section>

        {/* SECTION 1: REAL PRODUCT PREVIEW (CLIP-PATH CINEMA EXPAND) */}
        <section id="hero-expand" className="px-6 py-10 md:px-14 lg:px-20">
          <div className="mx-auto w-full max-w-[1380px]">
            <ProductCenterpiece
              t={previewContent}
              activePreviewLang={previewLang}
              onChangePreviewLang={setPreviewLang}
            />
          </div>
        </section>

        {/* SECTION 2 (CHAPTER A): BEFORE / AFTER ANTI-BYPASS */}
        <section
          id="anti-bypass-section"
          className="mx-auto max-w-[1380px] px-6 py-24 md:px-14 lg:px-20"
        >
          <div className="mb-12 max-w-3xl">
            <p className="font-mono-hud text-xs uppercase tracking-[0.15em] text-[#666660]">
              {t.compare.index}
            </p>
            <h2 className="mt-3 text-[clamp(2rem,4.6vw,4.2rem)] font-bold leading-[1.02] tracking-[-0.03em]">
              {t.compare.title}
            </h2>
            <p className="mt-4 text-base text-[#666660] md:text-lg">
              {t.compare.desc}
            </p>
          </div>

          <div
            ref={compareStageRef}
            className="compare-stage relative overflow-hidden rounded-2xl border border-[#111111]/15 bg-[#EAE8E1] select-none touch-pan-y"
          >
            {/* Clean Layer (Underneath / Full) */}
            <div className="bg-[#F5F4F0] p-6 sm:p-8 md:p-14">
              <div className="mb-6 flex items-center justify-between gap-3">
                <span className="font-mono-hud text-[11px] sm:text-xs font-semibold text-[#007A4D]">
                  {t.compare.rightLabel}
                </span>
                <span className="font-mono-hud text-[11px] sm:text-xs text-[#666660] whitespace-nowrap">
                  {t.compare.dragHint}:{" "}
                  <span ref={compareValRef}>54%</span>
                </span>
              </div>
              <div className="space-y-4">
                {t.compare.cleanLines.map((line, i) => (
                  <div
                    key={i}
                    className="flex flex-col gap-1 border-b border-[#111111]/10 pb-4 last:border-0"
                  >
                    <span className="font-mono-hud text-[11px] font-semibold text-[#007A4D]">
                      [{line.tag}]
                    </span>
                    <p className="text-sm sm:text-base md:text-xl font-medium text-[#111111]">
                      {line.text}
                    </p>
                  </div>
                ))}
              </div>
            </div>

            {/* Raw Obfuscated Layer (Clipped via CSS variable) */}
            <div className="compare-raw-layer absolute inset-0 bg-[#111111] p-6 sm:p-8 md:p-14 text-[#F5F4F0]">
              <div className="mb-6 flex items-center justify-between">
                <span className="font-mono-hud text-[11px] sm:text-xs font-semibold text-[#D92D20]">
                  {t.compare.leftLabel}
                </span>
              </div>
              <div className="space-y-4">
                {t.compare.rawLines.map((line, i) => (
                  <div
                    key={i}
                    className="border-b border-[#F5F4F0]/12 pb-4 last:border-0"
                  >
                    <p className="font-mono-hud text-xs sm:text-sm md:text-lg leading-relaxed text-[#F5F4F0]/90">
                      {line}
                    </p>
                  </div>
                ))}
              </div>
            </div>

            <input
              ref={compareInputRef}
              type="range"
              min={8}
              max={92}
              defaultValue={54}
              onChange={(e) => {
                userDraggedCompare.current = true;
                setComparePosDOM(Number(e.target.value));
              }}
              aria-label={t.compare.dragHint}
              className="compare-range-input absolute inset-0 z-20 h-full w-full cursor-ew-resize opacity-0"
            />

            {/* Divider Line & Knob */}
            <div className="compare-divider pointer-events-none absolute top-0 bottom-0 z-10 w-0.5 bg-[#D92D20]">
              <div className="compare-knob absolute top-1/2 -left-4 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-full bg-[#111111] text-[#F5F4F0] shadow-md">
                <MoveHorizontal className="h-4 w-4" />
              </div>
            </div>
          </div>
        </section>

        {/* SECTION 3 (CHAPTER B): 4 STICKY STACKING CARDS */}
        <section className="mx-auto max-w-[1380px] px-6 py-20 md:px-14 lg:px-20">
          <div className="mb-14 max-w-3xl">
            <p className="font-mono-hud text-xs uppercase tracking-[0.15em] text-[#666660]">
              {t.cases.index}
            </p>
            <h2 className="mt-3 text-[clamp(2rem,4.6vw,4.2rem)] font-bold leading-[1.02] tracking-[-0.03em]">
              {t.cases.title}
            </h2>
            <p className="mt-4 text-base text-[#666660] md:text-lg">
              {t.cases.desc}
            </p>
          </div>

          <div className="space-y-8 md:pb-16">
            {t.cases.items.map((item) => (
              <article
                key={item.num}
                className="stack-card-sticky flex min-h-[54vh] md:min-h-[82vh] flex-col justify-between rounded-2xl border border-[#111111]/14 bg-[#EAE8E1] p-8 md:p-14 will-change-transform"
              >
                <div className="flex items-center justify-between border-b border-[#111111]/12 pb-6">
                  <span className="font-mono-hud text-xs font-semibold tracking-[0.14em] text-[#007A4D]">
                    {item.num} — {item.tag}
                  </span>
                  <a
                    href="/workspace"
                    className="font-mono-hud inline-flex items-center gap-1 text-xs font-medium text-[#111111] hover:text-[#007A4D]"
                  >
                    <span>/workspace</span>
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </a>
                </div>

                <div className="my-10 max-w-3xl">
                  <h3 className="text-[clamp(1.75rem,3.4vw,3.1rem)] font-bold leading-[1.08] tracking-[-0.025em]">
                    {item.title}
                  </h3>
                  <p className="mt-5 text-base leading-relaxed text-[#666660] md:text-lg">
                    {item.summary}
                  </p>
                </div>

                <div className="flex flex-wrap gap-2.5">
                  {item.meta.map((tag) => (
                    <span
                      key={tag}
                      className="font-mono-hud rounded-full border border-[#111111]/15 bg-[#F5F4F0] px-3.5 py-1.5 text-[11px] font-medium text-[#111111]"
                    >
                      {tag}
                    </span>
                  ))}
                </div>
              </article>
            ))}
          </div>
        </section>

        {/* SECTION 4 (CHAPTER E): EMPIRICAL METRICS + FINAL CTA */}
        <section
          id="metrics-section"
          className="mt-16 border-t border-[#111111]/12 bg-[#EAE8E1] px-6 py-24 md:px-14 lg:px-20"
        >
          <div className="mx-auto max-w-[1380px]">
            <div className="mb-14 max-w-3xl">
              <p className="font-mono-hud text-xs uppercase tracking-[0.15em] text-[#666660]">
                {t.metrics.index}
              </p>
              <h2 className="mt-3 text-[clamp(2rem,4.6vw,4.2rem)] font-bold leading-[1.02] tracking-[-0.03em]">
                {t.metrics.title}
              </h2>
              <p className="mt-4 text-base text-[#666660] md:text-lg">
                {t.metrics.desc}
              </p>
            </div>

            <div className="grid gap-px overflow-hidden rounded-2xl border border-[#111111]/15 bg-[#111111]/15 md:grid-cols-2 lg:grid-cols-4">
              {t.metrics.stats.map((stat, idx) => (
                <div key={idx} className="bg-[#F5F4F0] p-8 md:p-9">
                  <div className="font-mono-hud text-[clamp(2.4rem,4vw,3.4rem)] font-semibold tracking-tight text-[#111111]">
                    <span
                      className="metric-counter"
                      data-target={stat.value}
                      data-decimals={stat.decimals}
                    >
                      {stat.value.toFixed(stat.decimals)}
                    </span>
                    <span className="text-[#007A4D]">{stat.suffix}</span>
                  </div>
                  <div className="metric-divider my-4 h-px w-full bg-[#111111]/15" />
                  <h3 className="text-base font-bold text-[#111111]">
                    {stat.label}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#666660]">
                    {stat.sub}
                  </p>
                </div>
              ))}
            </div>

            <div className="mt-20 flex flex-col items-start justify-between gap-6 border-t border-[#111111]/15 pt-12 md:flex-row md:items-center">
              <h3 className="text-[clamp(1.75rem,3vw,2.75rem)] font-bold tracking-tight">
                {t.metrics.ctaTitle}
              </h3>
              <MagneticLink
                href="/workspace"
                className="inline-flex items-center gap-2.5 rounded-full bg-[#111111] px-8 py-4 text-sm font-semibold text-[#F5F4F0] hover:bg-[#007A4D] transition-colors"
              >
                <span>{t.metrics.ctaButton}</span>
                <ArrowUpRight className="h-4 w-4" />
              </MagneticLink>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-[#111111]/12 bg-[#F5F4F0] px-6 py-8 md:px-14 lg:px-20">
        <div className="mx-auto flex max-w-[1380px] flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <span className="hud-label">{t.footer.left}</span>
          <span className="hud-label">{t.footer.right}</span>
        </div>
      </footer>
    </div>
  );
}
