import type { useSidebarOrder } from '../functions/useSidebarOrder';
import {
  moveLink,
  sidebarOrder,
  type Section,
  type SidebarId,
  sidebarItems,
} from '../functions/sidebarOrder';
import useIsAdmin from '../functions/useIsAdmin';

export default function SidebarSettings({
  order,
  save,
  unsaved,
}: ReturnType<typeof useSidebarOrder>) {
  const admin = useIsAdmin();
  function group(name: Section) {
    const ids: SidebarId[] = order[name];
    return (
      <fieldset>
        <legend>{name}</legend>
        {ids.map((id, index) => {
          const label = sidebarItems[id].label;
          return (
            <div key={id}>
              <span>{label}</span>
              <button
                type="button"
                disabled={index === 0}
                aria-label={'Move ' + label + ' up'}
                onClick={() => save(moveLink(order, name, index, -1))}
              >
                ↑
              </button>
              <button
                type="button"
                disabled={index === ids.length - 1}
                aria-label={'Move ' + label + ' down'}
                onClick={() => save(moveLink(order, name, index, 1))}
              >
                ↓
              </button>
            </div>
          );
        })}
      </fieldset>
    );
  }
  return (
    <div className="settings-box-wrapper">
      <span>Sidebar order on this browser</span>
      <details className="cv-sidebar-order">
        <summary>Reorder links</summary>
        {group('Browse')}
        {admin && group('Manage')}
        <button
          type="button"
          onClick={() => save(admin ? sidebarOrder() : { ...order, Browse: sidebarOrder().Browse })}
        >
          Reset order
        </button>
        {unsaved && (
          <p role="status">This browser could not save your order. It will reset on reload.</p>
        )}
      </details>
    </div>
  );
}
