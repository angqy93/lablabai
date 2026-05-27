export function formatLastScan(iso: string | null | undefined): string {
  if (!iso) return "No scan yet";
  const d = new Date(iso);
  const now = Date.now();
  const diff = Math.max(0, now - d.getTime());
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return d.toLocaleDateString();
}

export function relationLabel(type: string): string {
  switch (type) {
    case "competitor": return "Competitor";
    case "customer":   return "Customer";
    case "supplier":   return "Supplier";
    case "adjacent":   return "Adjacent";
    default:           return type;
  }
}

export function pluralCount(n: number, label: string): string {
  return `${n} ${label}${n === 1 ? "" : "s"}`;
}
