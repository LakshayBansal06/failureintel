import { useUi } from "@/store/ui";
import { Dialog } from "../ui/overlays";
import { Kbd } from "../ui/primitives";

const SHORTCUTS: [string[], string][] = [
  [["Ctrl", "K"], "Command palette (search assets, incidents, documents, actions)"],
  [["?"], "This help overlay"],
  [["g", "o"], "Go to Overview"],
  [["g", "a"], "Go to Asset Explorer"],
  [["g", "k"], "Go to Knowledge Graph"],
  [["g", "s"], "Go to Sensor Intelligence"],
  [["g", "i"], "Go to Investigations"],
  [["g", "m"], "Go to Failure Memory"],
  [["g", "e"], "Go to Evidence & Audit"],
  [["g", "b"], "Go to Benchmark"],
  [["g", "u"], "Go to Ingestion"],
  [["["], "Collapse / expand navigation rail"],
  [["t"], "Toggle dark / paper theme"],
  [["p"], "Toggle performance mode (drops post-processing, lowers geometry detail)"],
  [["Esc"], "Close inspector or dialog"],
  [["Shift", "Click"], "Knowledge graph: multi-select two nodes to compute a path"],
];

export function HelpOverlay() {
  const open = useUi((s) => s.helpOpen);
  const set = useUi((s) => s.setHelp);
  return (
    <Dialog
      open={open}
      onOpenChange={set}
      title="Keyboard shortcuts"
      description="Every 3D view also has a keyboard-accessible table or list alternative."
      width={560}
    >
      <table className="w-full text-sm">
        <tbody>
          {SHORTCUTS.map(([keys, desc]) => (
            <tr key={desc} className="border-b border-hairline/60 last:border-0">
              <td className="w-32 py-1.5">
                <span className="flex gap-1">
                  {keys.map((k) => (
                    <Kbd key={k}>{k}</Kbd>
                  ))}
                </span>
              </td>
              <td className="py-1.5 text-steel">{desc}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Dialog>
  );
}
