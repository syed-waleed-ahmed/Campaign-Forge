import { useId, useRef } from "react";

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
  const actions: [Action, string][] = [
    ["duplicate", "Duplicate..."],
    archived ? ["unarchive", "Bring back"] : ["archive", "Archive"],
    ["delete", "Delete..."],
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
  return (
    <>
      <button ref={button} type="button" className="row-menu-button" popoverTarget={id}>
        <span aria-hidden="true">...</span>
        <span className="hidden">Actions for {name}</span>
      </button>
      <div ref={menu} id={id} popover="auto" className="row-menu" onToggle={(event) => event.newState === "open" && place()}>
        {actions.map(([action, label]) => (
          <button
            key={action}
            type="button"
            popoverTarget={id}
            popoverTargetAction="hide"
            onClick={() => onChoose(action)}
          >
            {label}
          </button>
        ))}
      </div>
    </>
  );
}
