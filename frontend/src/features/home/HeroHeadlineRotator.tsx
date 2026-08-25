import { useEffect, useState, type ReactNode } from "react";

const HERO_HEADLINES = [
  "Say goodbye to 1,000-question intake forms.",
  "Governance at the speed of AI.",
  "AI-first intake. Agentic by design.",
  "Agentic governance that keeps pace with your AI portfolio.",
  "Where governance velocity meets AI velocity.",
  "Intake in minutes. Governance in stride. AI at full speed.",
] as const;

const ROTATION_MS = 5_000;
const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

function prefersReducedMotion() {
  return window.matchMedia(REDUCED_MOTION_QUERY).matches;
}

interface HeroHeadlineRotatorProps {
  description: ReactNode;
}

export function HeroHeadlineRotator({ description }: HeroHeadlineRotatorProps) {
  const [activeIndex, setActiveIndex] = useState(0);
  const [reducedMotion, setReducedMotion] = useState(prefersReducedMotion);
  const [pageVisible, setPageVisible] = useState(() => document.visibilityState !== "hidden");

  useEffect(() => {
    const query = window.matchMedia(REDUCED_MOTION_QUERY);
    const updatePreference = () => {
      setReducedMotion(query.matches);
      if (query.matches) setActiveIndex(0);
    };
    query.addEventListener("change", updatePreference);
    return () => query.removeEventListener("change", updatePreference);
  }, []);

  useEffect(() => {
    const updateVisibility = () => setPageVisible(document.visibilityState !== "hidden");
    document.addEventListener("visibilitychange", updateVisibility);
    return () => document.removeEventListener("visibilitychange", updateVisibility);
  }, []);

  useEffect(() => {
    if (reducedMotion || !pageVisible) return undefined;

    const timer = window.setTimeout(() => {
      setActiveIndex((current) => (current + 1) % HERO_HEADLINES.length);
    }, ROTATION_MS);

    return () => window.clearTimeout(timer);
  }, [activeIndex, pageVisible, reducedMotion]);

  return (
    <div className="auth-headline-rotator">
      <h1 className="auth-rotator-headline">
        {HERO_HEADLINES.map((headline, index) => (
          <span
            className={index === activeIndex ? "is-active" : undefined}
            aria-hidden={index === activeIndex ? undefined : true}
            key={headline}
          >
            {headline}
          </span>
        ))}
      </h1>
      <p>{description}</p>
    </div>
  );
}
