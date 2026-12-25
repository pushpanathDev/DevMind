import { hierarchy, treemap } from "d3-hierarchy";
import type { CityFile } from "../types";
import type { Box } from "./camera";

const MAX_BUILDINGS = 300;

/** A function that has left its building: its rows, and how far the building is open. */
export interface Gap {
  key: string;
  start: number;
  end: number;
  open: number;
  /** How far it was open when the picture started, and where it goes. */
  from: number;
  goal: number;
}

/** One file. Its lines are drawn on the walls. */
export interface Building extends Box {
  index: number;
  name: string;
  rows: number;
  /** [indent, length] of every line. */
  lines: [number, number][];
  /** How far it stands and how bright it is, now and when the picture started. */
  up: number;
  bright: number;
  upFrom: number;
  brightFrom: number;
  gap: Gap | null;
}

interface TreeNode {
  children: Map<string, TreeNode>;
  building: Building | null;
}

/** Gives every file its place on the ground, folder by folder. The result is found by path. */
export function planCity(files: CityFile[], up: number): Map<string, Building> {
  const longest = [...files].sort((a, b) => b.n - a.n).slice(0, MAX_BUILDINGS);
  const city = new Map<string, Building>();
  const root: TreeNode = { children: new Map(), building: null };

  for (const { p: path, n: rows, L: lines } of longest) {
    const parts = path.split("/");
    const building: Building = {
      index: city.size, name: parts[parts.length - 1], rows: Math.max(1, rows), lines,
      x0: 0, x1: 0, z0: 0, z1: 0, height: 0.62 * Math.pow(rows / Math.max(1, longest[0].n), 0.55),
      up, bright: 0.5, upFrom: up, brightFrom: 0.5, gap: null,
    };
    city.set(path, building);
    let node = root;
    for (const part of parts) {
      let child = node.children.get(part);
      if (!child) {
        child = { children: new Map(), building: null };
        node.children.set(part, child);
      }
      node = child;
    }
    node.building = building;
  }

  const tree = hierarchy(root, (node) => (node.children.size > 0 ? node.children.values() : null))
    .sum((node) => (node.building ? Math.pow(node.building.rows, 0.62) : 0))
    .sort((a, b) => (b.value ?? 0) - (a.value ?? 0));
  // Many files need narrow streets, or nothing is left for the buildings.
  const street = Math.min(1, Math.sqrt(80 / Math.max(1, city.size)));
  const plan = treemap<TreeNode>().size([2.7, 1.7]).paddingInner(0.035 * street).paddingOuter(0.03 * street)(tree);

  for (const node of plan.leaves()) {
    const { building } = node.data;
    if (!building) continue;
    const w = (node.x1 - node.x0) * 0.1;
    const d = (node.y1 - node.y0) * 0.14;
    building.x0 = node.x0 - 1.35 + w;
    building.x1 = node.x1 - 1.35 - w;
    building.z0 = 0.85 - node.y1 + d;
    building.z1 = 0.85 - node.y0 - d;
  }
  return city;
}
