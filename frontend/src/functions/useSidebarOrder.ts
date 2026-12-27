import { useState } from 'react';
import { sidebarOrder, type SidebarOrder } from './sidebarOrder';

export function useSidebarOrder(user: number) {
  const key = 'channelvault:' + user + ':sidebar-order';
  const [order, setOrder] = useState(() => {
    try {
      return sidebarOrder(JSON.parse(localStorage.getItem(key) ?? 'null'));
    } catch {
      return sidebarOrder();
    }
  });
  const [unsaved, setUnsaved] = useState(false);
  function save(next: SidebarOrder) {
    setOrder(next);
    try {
      localStorage.setItem(key, JSON.stringify(next));
      setUnsaved(false);
    } catch {
      setUnsaved(true);
    }
  }
  return { order, save, unsaved };
}
