export function LogoMark({ className }: { className: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 22 22" fill="none" className={className}>
      <path d="M4 3h6a8 8 0 0 1 0 16H4" stroke="#eceeef" strokeWidth="2.4" />
      <circle cx="10" cy="11" r="2.6" fill="#c8ff2e" />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="flex items-center gap-2.5 text-lg font-bold tracking-[-0.02em]">
      <LogoMark className="h-[22px] w-[22px]" />
      DevMind
    </span>
  );
}
