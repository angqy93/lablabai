import type { Direction } from "@/lib/types";

const LABEL: Record<Direction, string> = {
  positive: "Bullish",
  negative: "Bearish",
  neutral: "Neutral",
};

export function DirectionChip({ direction }: { direction: Direction }) {
  const cls =
    direction === "positive"
      ? "chip chip-bullish"
      : direction === "negative"
      ? "chip chip-bearish"
      : "chip chip-neutral";
  return <span className={cls}>{LABEL[direction]}</span>;
}
