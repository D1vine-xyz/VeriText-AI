import { ReactNode, useEffect, useRef } from "react";
import gsap from "gsap";

interface MagneticLinkProps {
  href: string;
  className?: string;
  children: ReactNode;
  strength?: number;
}

export function MagneticLink({
  href,
  className = "",
  children,
  strength = 0.28,
}: MagneticLinkProps) {
  const ref = useRef<HTMLAnchorElement>(null);
  const xToRef = useRef<gsap.QuickToFunc | null>(null);
  const yToRef = useRef<gsap.QuickToFunc | null>(null);

  useEffect(() => {
    if (!ref.current) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    xToRef.current = gsap.quickTo(ref.current, "x", {
      duration: 0.45,
      ease: "power3.out",
    });
    yToRef.current = gsap.quickTo(ref.current, "y", {
      duration: 0.45,
      ease: "power3.out",
    });
    return () => {
      xToRef.current = null;
      yToRef.current = null;
    };
  }, []);

  const handleMouseMove = (e: React.MouseEvent<HTMLAnchorElement>) => {
    if (!ref.current || !xToRef.current || !yToRef.current) return;
    const rect = ref.current.getBoundingClientRect();
    const offsetX = e.clientX - (rect.left + rect.width / 2);
    const offsetY = e.clientY - (rect.top + rect.height / 2);
    xToRef.current(offsetX * strength);
    yToRef.current(offsetY * strength);
  };

  const handleMouseLeave = () => {
    if (xToRef.current) xToRef.current(0);
    if (yToRef.current) yToRef.current(0);
  };

  return (
    <a
      ref={ref}
      href={href}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      className={`motion-safe:active:scale-[0.97] ${className}`}
    >
      {children}
    </a>
  );
}
