import type { RepoFile } from "./types";

export interface Folder {
  path: string;
  /** Holds several names when the folders between them have nothing else: "src/requests". */
  name: string;
  folders: Folder[];
  files: RepoFile[];
}

/** Folders that say little about how the project works. */
const SIDE_FOLDERS = /(^|\/)(tests?|__tests__|testing|docs?|examples?)(\/|$)/i;

/** The folder with the most definitions in its own files, or null. */
function findMainFolder(files: RepoFile[]): string | null {
  const counts = new Map<string, number>();
  let main: string | null = null;
  let most = 0;
  for (const file of files) {
    const end = file.path.lastIndexOf("/");
    const folder = file.path.slice(0, end);
    if (end < 0 || SIDE_FOLDERS.test(folder)) continue;
    const count = (counts.get(folder) ?? 0) + file.symbol_count;
    counts.set(folder, count);
    if (count > most) {
      main = folder;
      most = count;
    }
  }
  return main;
}

/** True for the folder itself and for every folder around it. */
export function leadsTo(folder: string, target: string | null): boolean {
  return target !== null && `${target}/`.startsWith(`${folder}/`);
}

/** Joins folders that hold only one folder, and puts the way to the main folder first. */
function tidy(folder: Folder, main: string | null): Folder {
  const folders: Folder[] = [];
  for (let child of folder.folders) {
    while (child.files.length === 0 && child.folders.length === 1) {
      const only = child.folders[0];
      child = { ...only, name: `${child.name}/${only.name}` };
    }
    folders.push(tidy(child, main));
  }
  folders.sort((a, b) => {
    const aLeads = leadsTo(a.path, main);
    if (aLeads !== leadsTo(b.path, main)) return aLeads ? -1 : 1;
    return a.name.localeCompare(b.name);
  });
  return { ...folder, folders };
}

/** The files as folders. main is the path of the folder that is open at first. */
export function buildFileTree(files: RepoFile[]): { root: Folder; main: string | null } {
  const root: Folder = { path: "", name: "", folders: [], files: [] };
  const known = new Map<string, Folder>([["", root]]);
  for (const file of files) {
    let folder = root;
    const names = file.path.split("/").slice(0, -1);
    for (const name of names) {
      const path = folder.path ? `${folder.path}/${name}` : name;
      let next = known.get(path);
      if (!next) {
        next = { path, name, folders: [], files: [] };
        known.set(path, next);
        folder.folders.push(next);
      }
      folder = next;
    }
    folder.files.push(file);
  }
  const main = findMainFolder(files);
  return { root: tidy(root, main), main };
}
