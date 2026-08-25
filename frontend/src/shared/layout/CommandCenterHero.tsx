import type { ReactNode } from "react";
import { ElevanceSupergraphic } from "@/shared/layout/ElevanceSupergraphic";

interface CommandCenterHeroProps {
  name: string;
  description: string;
  action?: ReactNode;
}

/** One greeting surface for Submitter, Reviewer, Task Force Lead and Admin. */
export function CommandCenterHero({ name, description, action }: CommandCenterHeroProps) {
  return (
    <section className="ux-command-hero">
      <div className="ux-command-hero-copy">
        {/* Product first, owning organisation under it — the lockup used on
            the deck. Text only: the existing brand assets already carry the
            logo elsewhere on the shell, and repeating it here would be a
            second mark on one screen. */}
        <span className="ux-command-hero-brand"><b>GovHub</b><small>Elevance Health</small></span>
        <h1>Good morning, {name}.</h1>
        <p>{description}</p>
      </div>
      {action}
      <div className="ux-command-hero-visual" aria-hidden="true">
        <img src="/brand/elevance-homepage-masthead.png" alt="" />
        <ElevanceSupergraphic />
      </div>
    </section>
  );
}
