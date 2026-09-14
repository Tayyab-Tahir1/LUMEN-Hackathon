import type { components } from "@/lib/api/types";

export type TickRecord = components["schemas"]["TickRecord"];

/** Fixed-capacity tick store keyed by tick index; oldest tick is evicted once `capacity` is exceeded. */
export interface TickRingBuffer {
  readonly capacity: number;
  readonly order: number[]; // insertion order of tick indices, oldest first
  readonly byTick: Record<number, TickRecord>;
}

export function createRingBuffer(capacity: number): TickRingBuffer {
  return { capacity, order: [], byTick: {} };
}

export function pushTick(buffer: TickRingBuffer, record: TickRecord): TickRingBuffer {
  const alreadyPresent = record.tick in buffer.byTick;
  const order = alreadyPresent ? buffer.order : [...buffer.order, record.tick];
  const byTick = { ...buffer.byTick, [record.tick]: record };

  if (order.length <= buffer.capacity) {
    return { capacity: buffer.capacity, order, byTick };
  }

  const evicted = order[0];
  const trimmedOrder = order.slice(1);
  const trimmedByTick = { ...byTick };
  delete trimmedByTick[evicted];
  return { capacity: buffer.capacity, order: trimmedOrder, byTick: trimmedByTick };
}

export function getTick(buffer: TickRingBuffer, tick: number): TickRecord | undefined {
  return buffer.byTick[tick];
}

export function latestTick(buffer: TickRingBuffer): number | undefined {
  return buffer.order.length > 0 ? buffer.order[buffer.order.length - 1] : undefined;
}
