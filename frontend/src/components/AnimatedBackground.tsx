"use client";

export function AnimatedBackground({ subtle = false }: { subtle?: boolean }) {
  return (
    <div
      aria-hidden
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden"
    >
      {/* Subtle radial gradient — warm center glow */}
      <div
        className="absolute inset-0"
        style={{
          background: subtle
            ? "radial-gradient(ellipse 60% 50% at 50% 0%, rgba(59,130,246,0.03) 0%, transparent 70%)"
            : "radial-gradient(ellipse 60% 50% at 50% 0%, rgba(59,130,246,0.04) 0%, transparent 70%)",
        }}
      />

      {/* Dot grid — subtle, premium texture */}
      <div
        className="absolute inset-0 dot-grid animate-bg-grid"
        style={{ opacity: subtle ? 0.2 : 0.35 }}
      />

      {/* Bottom fade to base */}
      <div className="absolute bottom-0 left-0 right-0 h-40 bg-gradient-to-t from-dm-base to-transparent" />
    </div>
  );
}
