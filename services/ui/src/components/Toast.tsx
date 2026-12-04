import { CircleAlert, CircleCheck, Info } from 'lucide-react';
import { useEffect, useSyncExternalStore } from 'react';

type Tone = 'good' | 'bad' | 'brand';

interface ToastItem {
  id: number;
  message: string;
  tone: Tone;
}

const SHOW_MS = 4500;
const ICONS = { good: CircleCheck, bad: CircleAlert, brand: Info };

let items: ToastItem[] = [];
let sequence = 0;
const listeners = new Set<() => void>();

function publish(next: ToastItem[]): void {
  items = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Show a short confirmation in the corner of the screen. It leaves by itself. */
export function toast(message: string, tone: Tone = 'good'): void {
  sequence += 1;
  const id = sequence;
  publish([...items, { id, message, tone }]);
  setTimeout(() => publish(items.filter((item) => item.id !== id)), SHOW_MS);
}

/** Where toasts appear. Rendered once, by the layout. */
export function Toaster() {
  const list = useSyncExternalStore(subscribe, () => items);
  useEffect(
    () => () => {
      items = [];
    },
    [],
  );
  if (list.length === 0) return null;
  return (
    <div className="toasts">
      {list.map((item) => {
        const Icon = ICONS[item.tone];
        return (
          <div key={item.id} className={`toast tone-${item.tone}`} role="status">
            <Icon size={18} />
            {item.message}
          </div>
        );
      })}
    </div>
  );
}
