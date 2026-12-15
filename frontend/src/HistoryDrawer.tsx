import { useEffect, useId, useRef, useState, type ReactNode } from "react";

export default function HistoryDrawer({ children }: {
  children: (close: () => void) => ReactNode;
}) {
  const drawer = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    const mobile = window.matchMedia("(max-width: 600px)");
    const closeOnDesktop = () => { if (!mobile.matches) drawer.current?.close(); };
    closeOnDesktop();
    mobile.addEventListener("change", closeOnDesktop);
    return () => mobile.removeEventListener("change", closeOnDesktop);
  }, [open]);

  function close() { drawer.current?.close(); }

  return <>
    <button type="button" className="history-trigger" aria-haspopup="dialog" aria-controls={id}
      onClick={() => { drawer.current?.showModal(); setOpen(true); }}>History</button>
    <dialog ref={drawer} id={id} className="history-drawer" aria-labelledby={`${id}-title`}
      onClose={() => setOpen(false)} onClick={event => {
        if (event.target === event.currentTarget) close();
      }}>
      <div className="history-drawer-heading">
        <h2 id={`${id}-title`}>History</h2>
        <button type="button" onClick={close}>Close</button>
      </div>
      {open && <div className="sidebar-history history-drawer-body">{children(close)}</div>}
    </dialog>
  </>;
}
