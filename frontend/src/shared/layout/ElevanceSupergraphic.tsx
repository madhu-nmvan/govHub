interface ElevanceSupergraphicProps {
  className?: string;
}

/** Elevance's three-line chevron supergraphic, shared by every persona hero. */
export function ElevanceSupergraphic({ className = "" }: ElevanceSupergraphicProps) {
  return (
    <svg
      className={`elevance-supergraphic ${className}`.trim()}
      viewBox="0 0 1179.3809 868.8643"
      aria-hidden="true"
      focusable="false"
    >
      <g fill="currentColor">
        <path d="M900.209 868.864 589.691 558.347 279.174 868.864 0 589.692l.39-.388L589.69 0l.39.39 589.3 589.302-279.172 279.172ZM1.556 589.692l277.618 277.617L589.69 556.792 900.21 867.31l277.617-277.617L589.69 1.557 1.556 589.692Z" />
        <path d="M900.209 783.204 589.691 472.687 279.174 783.204 85.66 589.69 589.691 85.66l504.03 504.03-193.512 193.514ZM87.217 589.69l191.957 191.96L589.69 471.13 900.21 781.65l191.957-191.96L589.69 87.215 87.217 589.69Z" />
        <path d="M900.209 697.544 589.691 387.026 279.174 697.544 171.32 589.69l418.371-418.37 418.371 418.37-107.853 107.854ZM589.691 385.472 900.21 695.989l106.299-106.299L589.69 172.876 172.875 589.69l106.299 106.299L589.69 385.472Z" />
      </g>
    </svg>
  );
}
