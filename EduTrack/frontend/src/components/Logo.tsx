/**
 * TATU — marca oficial.
 * O mascote usa o asset oficial `logo_tatu_azul.png` (nunca redesenhado em CSS/SVG).
 * `object-fit: contain` preserva proporção e transparência originais.
 */
export default function Logo({ size = 40 }: { size?: number }) {
  return (
    <img
      src="/logo_tatu_azul.png"
      alt="TATU"
      width={size}
      height={size}
      style={{ objectFit: "contain", display: "block" }}
    />
  );
}

export function BrandLockup({ compact = false }: { compact?: boolean }) {
  return (
    <div className="brand" style={compact ? { padding: 0 } : undefined}>
      <Logo size={compact ? 28 : 40} />
      {!compact && (
        <div>
          <div className="name">TATU</div>
          <div className="tag">Plataforma Educacional Inteligente</div>
        </div>
      )}
    </div>
  );
}
