import type { StoredEcosystemSelection } from "./types";

const ECO_KEY = (slug: string) => `ce.selected_ecosystem.${slug}`;
const LAST_KEY = "ce.last_active_company";

export function slugify(name: string): string {
  return name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_");
}

const empty = (): StoredEcosystemSelection => ({
  competitors: [],
  customers: [],
  suppliers: [],
  adjacent: [],
  custom: [],
});

export function getEcosystemSelection(primary: string): StoredEcosystemSelection {
  if (typeof window === "undefined") return empty();
  try {
    const raw = window.localStorage.getItem(ECO_KEY(slugify(primary)));
    if (!raw) return empty();
    return { ...empty(), ...JSON.parse(raw) };
  } catch {
    return empty();
  }
}

export function setEcosystemSelection(
  primary: string,
  selection: StoredEcosystemSelection
): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(
    ECO_KEY(slugify(primary)),
    JSON.stringify(selection)
  );
}

export function getLastActiveCompany(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(LAST_KEY);
}

export function setLastActiveCompany(name: string): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(LAST_KEY, name);
}
