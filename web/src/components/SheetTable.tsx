interface SheetTableProps {
  data: Record<string, string | number | boolean | null>[];
}

function formatCell(key: string, value: string | number | boolean | null): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "boolean") return value ? "Yes" : "";
  if (typeof value === "number") {
    // Currency-like columns
    if (["amount", "debit", "credit", "balance", "current_balance", "prior_year_balance", "variance", "overall", "performance", "trivial", "basis_amount", "total"].includes(key)) {
      return value.toLocaleString("en-US", { style: "currency", currency: "USD" });
    }
    // Percentage columns
    if (key === "variance_pct") {
      return value.toFixed(1) + "%";
    }
    return value.toLocaleString();
  }
  return String(value);
}

export default function SheetTable({ data }: SheetTableProps) {
  if (!data || data.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-zinc-500 text-sm">
        No data
      </div>
    );
  }

  const columns = Object.keys(data[0]);

  return (
    <div className="h-full overflow-auto bg-[#0a1f1a]">
      <table className="w-full text-sm border-collapse">
        <thead className="sticky top-0 z-10">
          <tr className="bg-[#0d2a22] border-b border-emerald-900/40">
            {columns.map((col) => (
              <th
                key={col}
                className="px-3 py-2 text-left text-xs font-semibold text-zinc-400 whitespace-nowrap"
              >
                {col.replace(/_/g, " ")}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.map((row, ri) => {
            const flagged = row.exceeds_materiality === true;
            return (
              <tr
                key={ri}
                className={`border-b border-emerald-900/20 ${
                  flagged
                    ? "bg-red-900/20 text-red-300"
                    : ri % 2 === 0
                      ? "bg-[#0a1f1a]"
                      : "bg-emerald-900/10"
                }`}
              >
                {columns.map((col) => (
                  <td key={col} className="px-3 py-1.5 whitespace-nowrap font-mono text-xs text-zinc-300">
                    {formatCell(col, row[col] as string | number | boolean | null)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
