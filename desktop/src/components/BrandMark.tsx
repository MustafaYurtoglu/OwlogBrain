import brandMarkUrl from "../assets/brand/owlogbrain-mark-128.png";

export function BrandMark({
  size = 26,
  decorative = true,
  className = "",
}: {
  size?: number;
  decorative?: boolean;
  className?: string;
}) {
  return (
    <img
      src={brandMarkUrl}
      width={size}
      height={size}
      alt={decorative ? "" : "OwlogBrain"}
      aria-hidden={decorative ? "true" : undefined}
      draggable={false}
      className={`brand-mark shrink-0 select-none object-contain ${className}`.trim()}
      style={{ width: size, height: size }}
    />
  );
}
