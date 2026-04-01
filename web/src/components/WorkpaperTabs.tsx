interface WorkpaperTabsProps {
  sheetNames: string[];
  activeSheet: string;
  onSelect: (name: string) => void;
}

export default function WorkpaperTabs({ sheetNames, activeSheet, onSelect }: WorkpaperTabsProps) {
  const tabs = ["Transactions", ...sheetNames];

  return (
    <div className="flex items-center bg-[#0d1b16] border-b border-emerald-900/40 overflow-x-auto">
      {tabs.map((name) => (
        <button
          key={name}
          onClick={() => onSelect(name)}
          className={`px-4 py-1.5 text-xs font-medium whitespace-nowrap border-r border-emerald-900/30 transition-colors ${
            name === activeSheet
              ? "text-white bg-[#0a1f1a] border-b-2 border-b-emerald-500"
              : "text-zinc-500 hover:text-zinc-300 hover:bg-emerald-900/20"
          }`}
        >
          {name}
        </button>
      ))}
    </div>
  );
}
