/** The product mark: a tick on the brand tile. Decorative, the name stands next to it. */
export function Logo({ size = 18 }: { size?: number }) {
  return (
    <span className="brand-mark" aria-hidden="true">
      <svg
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M5 12.8l4.4 4.4L19 7.4" />
      </svg>
    </span>
  );
}
