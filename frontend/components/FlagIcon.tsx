export default function FlagIcon({ color, className = "size-4" }: { color: string; className?: string }) {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" className={`shrink-0 ${className}`} style={{ color }}>
      <path d="M2.75 1.5v13" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
      <path d="M3.6 2.4c1.7-.9 3.3-.9 4.9 0s3.2.9 4.9 0v7c-1.7.9-3.3.9-4.9 0s-3.2-.9-4.9 0z" fill="currentColor" />
    </svg>
  );
}
