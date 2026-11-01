export function Mark({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="2" fill="var(--accent)" />
      <text x="16" y="24" textAnchor="middle" fontFamily="var(--font-serif-display), Georgia, serif" fontSize="24" fill="#fff">r</text>
    </svg>
  );
}
