export const PATHS = {
  lock: "M7 11V8a5 5 0 0 1 10 0v3M6 11h12v9H6z",
  broken: "M7 11V8a5 5 0 0 1 9.6-2M6 11h12v9H6zM10 14l4 3m0-3l-4 3",
  eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  check: "M5 12.5l4.5 4.5L19 7.5",
  cross: "M6 6l12 12M18 6L6 18",
  pen: "M4 20l1-4.5L16.5 4 20 7.5 8.5 19zM14 6.5l3.5 3.5",
  swap: "M5 9h13l-3.5-3.5M19 15H6l3.5 3.5",
  files: "M5 4h9l5 5v11H5zM14 4v5h5",
  text: "M5 6h14M5 11h14M5 16h9",
  hint: "M4 5h16v11H10l-5 4v-4H4z",
  next: "M9 5.500l6.500 6.500L9 18.500",
  back: "M9 14l-4.500-4.500L9 5M4.500 9.500H14a5.500 5.500 0 0 1 0 11h-3",
  warn: "M12 4l9 16H3zM12 10v4.5M12 17v.4",
  dash: "M6 12h12",
  stop: "M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM12 8v5M12 16v.4",
  review: "M4 6h15M4 11h8M4 16h5M12.5 16.500l3 3 5-6.500",
  up: "M12 16V5m-4.5 4.5L12 5l4.5 4.5M5 19h14",
  down: "M12 5v11m-4.5-4.5L12 16l4.5-4.5M5 19h14",
  trash: "M5 7h14M10 7V4.5h4V7M7 7l1 13h8l1-13",
  moon: "M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
} as const;
export type IconName = keyof typeof PATHS;

export const Icon = ({ name, size = 18 }: { name: IconName; size?: number }) => (
  <svg
    className="icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true"
    fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round"
  >
    <path d={PATHS[name]} />
  </svg>
);
