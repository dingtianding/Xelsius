"use client";

import { useCallback, useRef, useState } from "react";
import SpreadsheetGrid from "@/components/SpreadsheetGrid";
import SheetTable from "@/components/SheetTable";
import WorkpaperTabs from "@/components/WorkpaperTabs";
import Sidebar from "@/components/Sidebar";
import { streamAgent, askAgent, uploadFile, proposeCellEdit, applyDiff } from "@/lib/api";
import { SAMPLE_TRANSACTIONS } from "@/lib/sample-data";
import type { Transaction, Diff, CellChange, AuditEntry, StreamStep } from "@/lib/types";

export default function Home() {
  const [transactions, setTransactions] = useState<Transaction[]>(SAMPLE_TRANSACTIONS);
  const [pendingDiff, setPendingDiff] = useState<Diff | null>(null);
  const [pendingTool, setPendingTool] = useState("");
  const [pendingChanges, setPendingChanges] = useState<CellChange[]>([]);
  const [auditLog, setAuditLog] = useState<AuditEntry[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState("");
  const [sheets, setSheets] = useState<Record<string, Record<string, string | number | boolean | null>[]>>({});
  const [activeSheet, setActiveSheet] = useState("Transactions");

  const [textResponse, setTextResponse] = useState("");
  const [streamSteps, setStreamSteps] = useState<StreamStep[]>([]);
  const wsCleanupRef = useRef<(() => void) | null>(null);

  async function handlePrompt(prompt: string, mode: string = "agent") {
    setError("");
    setIsLoading(true);
    setPendingDiff(null);
    setPendingChanges([]);
    setTextResponse("");
    setStreamSteps([]);

    // Clean up any previous WebSocket
    wsCleanupRef.current?.();
    wsCleanupRef.current = null;

    try {
      if (mode === "ask" || mode === "plan") {
        const res = await askAgent(prompt, mode);
        setTextResponse(res.message);
        setIsLoading(false);
      } else {
        // Stream agent decisions via WebSocket
        const cleanup = streamAgent(
          prompt,
          (step) => {
            setStreamSteps((prev) => [...prev, step]);
          },
          (result) => {
            setPendingDiff(result.diff);
            setPendingTool(result.tool);
            if (result.diff.type === "update_cells") {
              setPendingChanges(result.diff.changes);
            }
            setAuditLog((prev) => [
              {
                prompt,
                tool: result.tool,
                args: result.args,
                diff: result.diff,
                timestamp: new Date().toISOString(),
              },
              ...prev,
            ]);
            setIsLoading(false);
          },
          (message) => {
            setError(message);
            setIsLoading(false);
          },
        );
        wsCleanupRef.current = cleanup;
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      setIsLoading(false);
    }
  }

  // Accept a single change — apply it on the backend
  const handleAcceptChange = useCallback(async (change: CellChange) => {
    const singleDiff: Diff = { type: "update_cells", changes: [change] };
    try {
      const res = await applyDiff(singleDiff);
      setTransactions(res.transactions);
    } catch {
      // Fallback: apply locally
      setTransactions((prev) => {
        const next = prev.map((t) => ({ ...t }));
        (next[change.row] as Record<string, string | number>)[change.column] = change.after;
        return next;
      });
    }
    setPendingChanges((prev) => {
      const next = prev.filter(
        (c) => !(c.row === change.row && c.column === change.column)
      );
      if (next.length === 0) {
        setPendingDiff(null);
        setPendingTool("");
      }
      return next;
    });
  }, []);

  const handleRejectChange = useCallback((change: CellChange) => {
    setPendingChanges((prev) => {
      const next = prev.filter(
        (c) => !(c.row === change.row && c.column === change.column)
      );
      if (next.length === 0) {
        setPendingDiff(null);
        setPendingTool("");
      }
      return next;
    });
  }, []);

  async function handleAcceptAll() {
    if (!pendingDiff) return;

    if (pendingDiff.type === "update_cells" && pendingChanges.length > 0) {
      const diff: Diff = { type: "update_cells", changes: pendingChanges };
      try {
        const res = await applyDiff(diff);
        setTransactions(res.transactions);
      } catch {
        // Fallback: apply locally
        setTransactions((prev) => {
          const next = prev.map((t) => ({ ...t }));
          for (const change of pendingChanges) {
            (next[change.row] as Record<string, string | number>)[change.column] =
              change.after;
          }
          return next;
        });
      }
    }

    if (pendingDiff.type === "create_sheet") {
      setSheets((prev) => ({ ...prev, [pendingDiff.name]: pendingDiff.data }));
      setActiveSheet(pendingDiff.name);
    }

    setPendingDiff(null);
    setPendingTool("");
    setPendingChanges([]);
  }

  function handleRejectAll() {
    setPendingDiff(null);
    setPendingTool("");
    setPendingChanges([]);
  }

  // Cell edit → apply directly (human edits skip the accept/reject flow)
  const handleCellEdit = useCallback(
    async (rowIndex: number, column: string, value: string | number) => {
      try {
        const res = await proposeCellEdit(rowIndex, column, value);
        const applied = await applyDiff(res.diff);
        setTransactions(applied.transactions);
      } catch {
        // Fallback: apply locally
        setTransactions((prev) => {
          const next = prev.map((t) => ({ ...t }));
          (next[rowIndex] as Record<string, string | number>)[column] = value;
          return next;
        });
      }
    },
    [],
  );

  async function handleFileUpload(file: File) {
    setError("");
    setIsUploading(true);
    try {
      const res = await uploadFile(file);
      setTransactions(res.transactions);
      setPendingDiff(null);
      setPendingChanges([]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setIsUploading(false);
    }
  }

  // --- Resizable sidebar ---
  const [sidebarWidth, setSidebarWidth] = useState(380);
  const isDragging = useRef(false);
  const startX = useRef(0);
  const startWidth = useRef(380);

  function handleMouseDown(e: React.MouseEvent) {
    isDragging.current = true;
    startX.current = e.clientX;
    startWidth.current = sidebarWidth;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";

    function onMouseMove(ev: MouseEvent) {
      if (!isDragging.current) return;
      const delta = startX.current - ev.clientX;
      const newWidth = Math.min(Math.max(startWidth.current + delta, 280), 720);
      setSidebarWidth(newWidth);
    }

    function onMouseUp() {
      isDragging.current = false;
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      document.removeEventListener("mousemove", onMouseMove);
      document.removeEventListener("mouseup", onMouseUp);
    }

    document.addEventListener("mousemove", onMouseMove);
    document.addEventListener("mouseup", onMouseUp);
  }

  return (
    <div className="flex h-screen">
      {/* Spreadsheet Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {Object.keys(sheets).length > 0 && (
          <WorkpaperTabs
            sheetNames={Object.keys(sheets)}
            activeSheet={activeSheet}
            onSelect={setActiveSheet}
          />
        )}
        {activeSheet === "Transactions" ? (
          <SpreadsheetGrid
            transactions={transactions}
            pendingChanges={pendingChanges}
            onAcceptChange={handleAcceptChange}
            onRejectChange={handleRejectChange}
            onCellEdit={handleCellEdit}
          />
        ) : (
          <SheetTable data={sheets[activeSheet] ?? []} />
        )}
      </div>

      {/* Resize Handle */}
      <div
        onMouseDown={handleMouseDown}
        className="w-1 cursor-col-resize bg-emerald-900/40 hover:bg-emerald-500 active:bg-emerald-400 transition-colors flex-shrink-0"
      />

      {/* Sidebar */}
      <div
        style={{ width: sidebarWidth }}
        className="border-l border-emerald-900/30 flex-shrink-0 overflow-hidden"
      >
        <Sidebar
          onPrompt={handlePrompt}
          isLoading={isLoading}
          error={error}
          pendingDiff={pendingDiff}
          pendingTool={pendingTool}
          pendingChanges={pendingChanges}
          onAcceptAll={handleAcceptAll}
          onRejectAll={handleRejectAll}
          auditLog={auditLog}
          onFileUpload={handleFileUpload}
          isUploading={isUploading}
          transactions={transactions}
          onClearError={() => setError("")}
          textResponse={textResponse}
          streamSteps={streamSteps}
        />
      </div>
    </div>
  );
}
