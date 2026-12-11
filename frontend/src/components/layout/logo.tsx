// Ignis & Terra Health mark (from Juan's palette page): Terra = earth/teal, Ignis = ember flame with a cross.
export function Logo({ size = 32 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="38" r="22" fill="#0F6B63" />
      <path d="M10 42 C20 36 30 46 54 38 L54 44 C44 58 20 58 10 44Z" fill="#0A3B37" />
      <path d="M32 6 C40 16 44 22 44 30 A12 12 0 0 1 20 30 C20 24 24 20 26 14 C28 20 30 22 32 22 C30 16 30 10 32 6Z" fill="#E0613F" stroke="#fff" strokeWidth="2.5" />
      <path d="M28 31 h8 M32 27 v8" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

export function Wordmark() {
  return <span className="text-lg font-extrabold tracking-tight text-[var(--brand-primary)]">Ignis &amp; Terra Health</span>;
}
