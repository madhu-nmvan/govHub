import type { SVGProps } from "react";

/**
 * Elevance Health brand marks.
 *
 * The geometry is Elevance's own, taken verbatim from the logo the corporate
 * site serves (`/content/dam/.../logos/Apex-Header.svg`) — not redrawn, not
 * approximated. `ElevanceMark` is the chevron from that lockup on its own;
 * `ElevanceSupergraphic` is the nested-chevron motif the brand uses as a
 * background device. The full lockup stays a file (`/elevance-health-logo.svg`)
 * so it is served byte-identical to what elevancehealth.com ships.
 */

/** The chevron, alone. Inherits `currentColor` so it can sit on navy or white. */
export function ElevanceMark({ size = 16, ...rest }: { size?: number } & SVGProps<SVGSVGElement>) {
  return (
    <svg
      width={size}
      height={(size * 51.43) / 121.43}
      viewBox="40.72 0 80.71 51.43"
      fill="currentColor"
      aria-hidden="true"
      {...rest}
    >
      <polygon points="110.3479309,51.4303741 81.075531,22.1590919 51.8032455,51.429924 40.7237663,40.3518219 81.0757751,0 121.4276505,40.3524437" />
    </svg>
  );
}

/** Three nested chevrons — the brand supergraphic, used as a quiet backdrop. */
export function ElevanceSupergraphic(props: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 1179.38 868.86" fill="none" stroke="currentColor" aria-hidden="true" {...props}>
      <path strokeWidth="14" d="M589.69 8 8 589.69l271.17 271.17 310.52-310.52 310.52 310.52 271.17-271.17z" />
      <path strokeWidth="14" d="M589.69 93.66 93.66 589.69l185.51 185.51 310.52-310.52 310.52 310.52 185.51-185.51z" />
      <path strokeWidth="14" d="M589.69 179.32 179.32 589.69l99.85 99.85 310.52-310.52 310.52 310.52 99.85-99.85z" />
    </svg>
  );
}
