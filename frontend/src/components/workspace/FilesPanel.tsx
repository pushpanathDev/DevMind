"use client";

import { useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";
import type { RepoFiles } from "@/hooks/useRepoFiles";
import { buildFileTree, type Folder, leadsTo } from "@/lib/fileTree";
import { getFolderChoices, saveFolderChoices } from "@/lib/savedChoices";
import { fileName } from "@/lib/sources";
import type { RepoFile } from "@/lib/types";
import { SideHeader } from "./SideHeader";

const ROW_CLASS =
  "min-h-11 w-full pr-[22px] text-left font-mono -outline-offset-2 transition-colors hover:bg-dm-elevated lg:min-h-10";

/** A row starts where the name of its folder starts. */
function indent(depth: number) {
  return { paddingLeft: 22 + depth * 22 };
}

function FileRow({ file, depth, onPick }: { file: RepoFile; depth: number; onPick: (path: string) => void }) {
  return (
    <li>
      <button
        type="button"
        onClick={() => onPick(file.path)}
        title={file.path}
        style={indent(depth)}
        className={`${ROW_CLASS} grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3.5 text-[12.5px] text-dm-text-3 sm:grid-cols-[minmax(150px,30%)_minmax(0,1fr)_auto]`}
      >
        <span className="truncate text-[13.5px] text-dm-text-1">{fileName(file.path)}</span>
        <span className="hidden truncate sm:block">{file.symbols.join(", ")}</span>
        <span>{file.symbol_count > 0 && `${file.symbol_count} ${file.symbol_count === 1 ? "definition" : "definitions"}`}</span>
      </button>
    </li>
  );
}

interface FolderProps {
  folder: Folder;
  depth: number;
  isOpen: (folder: Folder) => boolean;
  onToggle: (folder: Folder) => void;
  onPick: (path: string) => void;
}

/** The folders and files inside one folder. */
function FolderContent({ folder, depth, isOpen, onToggle, onPick }: FolderProps) {
  return (
    <ul>
      {folder.folders.map((child) => (
        <li key={child.path}>
          <button
            type="button"
            onClick={() => onToggle(child)}
            aria-expanded={isOpen(child)}
            style={indent(depth)}
            className={`${ROW_CLASS} flex items-center gap-2 text-[13.5px] text-dm-code`}
          >
            <ChevronRight aria-hidden="true" className={`h-3.5 w-3.5 flex-shrink-0 transition-transform ${isOpen(child) ? "rotate-90" : ""}`} />
            <span className="truncate">{child.name}</span>
          </button>
          {isOpen(child) && (
            <FolderContent folder={child} depth={depth + 1} isOpen={isOpen} onToggle={onToggle} onPick={onPick} />
          )}
        </li>
      ))}
      {folder.files.map((file) => <FileRow key={file.path} file={file} depth={depth} onPick={onPick} />)}
    </ul>
  );
}

interface Props {
  repoId: string;
  repoFiles: RepoFiles;
  onPick: (path: string) => void;
  onClose?: () => void;
}

/** The files of the repo. A click on one prepares a question about it. */
export function FilesPanel({ repoId, repoFiles, onPick, onClose }: Props) {
  const { files, status, reload } = repoFiles;
  const { root, main } = useMemo(() => buildFileTree(files), [files]);
  /** Folders that the reader opened or closed, by path. Remembered for each repo. */
  const [changed, setChanged] = useState(() => getFolderChoices(repoId));

  const isOpen = (folder: Folder) => changed[folder.path] ?? leadsTo(folder.path, main);
  const toggle = (folder: Folder) => {
    const next = { ...changed, [folder.path]: !isOpen(folder) };
    setChanged(next);
    saveFolderChoices(repoId, next);
  };

  let note = "";
  if (status === "loading") note = "Loading the files…";
  else if (status === "failed") note = "Could not load the files.";
  else if (files.length === 0) note = "No files were indexed.";

  return (
    <div className="flex min-w-0 flex-1 flex-col">
      <SideHeader onClose={onClose}>
        <h2 className="font-semibold">Files</h2>
        <span className="ml-2 min-w-0 truncate text-[13.5px] text-dm-text-3">Pick one to ask about it</span>
      </SideHeader>
      <div className="min-h-0 flex-1 overflow-y-auto pb-4 pt-2">
        {note ? (
          <p role="status" className="px-[22px] py-2.5 text-dm-text-2">{note}</p>
        ) : (
          <FolderContent folder={root} depth={0} isOpen={isOpen} onToggle={toggle} onPick={onPick} />
        )}
        {status === "failed" && (
          <button type="button" onClick={reload} className="min-h-11 px-[22px] text-sm font-semibold transition-colors hover:text-dm-text-2">
            Try again
          </button>
        )}
      </div>
    </div>
  );
}
