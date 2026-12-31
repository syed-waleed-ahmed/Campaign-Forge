import {
  Archive,
  ArchiveRestore,
  Copy,
  Ellipsis,
  type LucideIcon,
  Trash2,
} from "lucide-react";
import { useId, useRef } from "react";
import { useMay } from "../../lib/may";

export type Action = "duplicate" | "archive" | "unarchive" | "delete";

/** What can be done with a campaign, behind one button in its row. */
export function RowMenu({
  name,
  archived,
  onChoose,
}: {
  name: string;
  archived: boolean;
  onChoose: (action: Action) => void;
}) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const mayEdit = useMay("edit");
  const mayDelete = useMay("delete");
  const actions: [Action, string, LucideIcon][] = [
    ["duplicate", "Duplicate...", Copy],
    archived ? ["unarchive", "Bring back", ArchiveRestore] : ["archive", "Archive", Archive],
    ...(mayDelete ? [["delete", "Delete...", Trash2] as [Action, string, LucideIcon]] : []),
  ];
  // The browser opens it above the page, at no place in particular: this puts it at the button.
  const place = () => {
    const from = button.current?.getBoundingClientRect();
    const panel = menu.current;
    if (!from || !panel) return;
    const fits = from.bottom + panel.offsetHeight + 8 < window.innerHeight;
    const top = fits ? from.bottom + 4 : from.top - panel.offsetHeight - 4;
    panel.style.top = `${window.scrollY + top}px`;
    panel.style.left = `${window.scrollX + from.right - panel.offsetWidth}px`;
    // In a window of another size the button is somewhere else.
    window.addEventListener("resize", () => panel.hidePopover(), { once: true });
  };
  if (!mayEdit) return null;
  return (
    <>
      <button ref={button} type="button" className="icon quiet" popoverTarget={id}>
        <Ellipsis />
        <span className="hidden">Actions for {name}</span>
      </button>
      <div ref={menu} id={id} popover="auto" className="row-menu" onToggle={(event) => event.newState === "open" && place()}>
        {actions.map(([action, label, Icon]) => (
          <button
            key={action}
            type="button"
            popoverTarget={id}
            popoverTargetAction="hide"
            onClick={() => onChoose(action)}
          >
            <Icon />
            {label}
          </button>
        ))}
        {!mayDelete && <p className="sub">Only an owner can delete a campaign.</p>}
      </div>
    </>
  );
}
