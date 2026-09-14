/**
 * Bus depots, indicative 110 kV grid supply points and transport hubs, ported from `GRID_POINTS` /
 * `DEPOTS` / `TRANSPORT_POINTS` in docs/design/canvas/build_realmap.py. Positions are indicative
 * placeholders (see design README open question 5 and `TRANSPORT_POINTS`' own comment — a real S8
 * registry replaces these), not surveyed substation/hub locations.
 */
import type { Tier } from "@/lib/colors";
import type { GlyphKind } from "./siteGlyphs";

export interface GridPoint {
  name: string;
  lon: number;
  lat: number;
}

export const GRID_POINTS: GridPoint[] = [
  { name: "Haabersti", lon: 24.66, lat: 59.426 },
  { name: "Kesklinn", lon: 24.762, lat: 59.428 },
  { name: "Nõmme", lon: 24.7, lat: 59.388 },
  { name: "Lasnamäe", lon: 24.872, lat: 59.44 },
  { name: "Pirita", lon: 24.836, lat: 59.47 },
];

export const DEPOTS: GridPoint[] = [
  { name: "Peterburi tee depot", lon: 24.842, lat: 59.433 },
  { name: "Kadaka depot", lon: 24.661, lat: 59.409 },
];

export interface TransportPoint {
  kind: GlyphKind;
  name: string;
  lon: number;
  lat: number;
  tier: Tier;
}

export const TRANSPORT_POINTS: TransportPoint[] = [
  { kind: "airport", name: "Lennart Meri airport", lon: 24.832, lat: 59.413, tier: "T0D" },
  { kind: "port", name: "Port · A/B terminals", lon: 24.757, lat: 59.447, tier: "T0D" },
  { kind: "port", name: "Port · D-terminal", lon: 24.768, lat: 59.444, tier: "T0D" },
  { kind: "rail_station", name: "Balti jaam", lon: 24.737, lat: 59.44, tier: "T1" },
  { kind: "rail_station", name: "Ülemiste station", lon: 24.789, lat: 59.423, tier: "T1" },
  { kind: "bus", name: "Bus terminal", lon: 24.764, lat: 59.426, tier: "T1" },
  { kind: "tram_depot", name: "Tram depot", lon: 24.735, lat: 59.421, tier: "T4" },
];

export const SHELTER_KINDS = new Set(["school", "sports_hall", "community_centre"]);
