/**
 * Answers waiting for the connection. When an answer, or its rating, can't be sent for want of a connection, it
 * waits here, on the device (localStorage, per user), and is sent again until the server has it: on the next
 * card, when the browser says it's back online, and every little while. Each answer carries the id the device
 * gave it (`client_id`: a retry never counts twice, even when the first try did reach the server) and when it
 * was given (sent as `answered_ms_ago`, measured on the device, so its clock needn't be right); the server records
 * it as of then. Items go in the order given, one at a time. A refusal (the deck is gone, the answer is too old)
 * drops the item, as sending it again can't change that; a lost session (401) waits for the next login.
 * See the ROADMAP decision "Studying survives a lost connection".
 */
import { useSyncExternalStore } from "react";
import { api, ApiError, unwrap, type Schemas } from "../api/client";

export type AnswerBody = Omit<Schemas["AttemptIn"], "answered_ms_ago"> & { client_id: string };

export type Item =
  | { kind: "answer"; uid: string; body: AnswerBody; answeredAt: number; tries?: number }
  | { kind: "rating"; attemptId: number; rating: number; tries?: number };

type Store = Pick<Storage, "getItem" | "setItem">;
type Send = (item: Item, now: number) => Promise<unknown>;

/** How long a study request may take before it's given up as a lost connection (then: the outbox, cards ahead). */
export const TIMEOUT_MS = 8000;
const SERVER_TRIES = 10; // a server error is retried this many times; a missing connection, for as long as it lasts

/** The request failed for want of a connection (or the server was down), not because it was refused. */
export function isConnectionError(e: unknown): boolean {
  return !(e instanceof ApiError) || e.status >= 500;
}

/** A random id for an answer. `crypto.randomUUID` only exists on https and localhost: a phone opening the dev
 * server by its IP has only `getRandomValues`. */
export function newId(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40; // version 4
  b[8] = (b[8] & 0x3f) | 0x80; // variant
  const hex = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export class Outbox {
  private key: string | null = null;
  private count = 0; // what useOutboxSize shows (useSyncExternalStore wants the same value until it changes)
  private listeners = new Set<() => void>();
  private flushing: Promise<boolean> | null = null;
  private failedAt = 0; // when a flush last stopped for want of a connection; 0 once one gets through
  /** Called after a flush that sent something: the screens showing what it changed refresh. */
  onSent: () => void = () => {};

  constructor(
    private store: () => Store | undefined,
    private send: Send,
  ) {}

  /** Whose outbox this is: each user's answers wait under their own key (another user on the same device never
   * sends them). */
  setUser(id: number | null) {
    this.key = id === null ? null : `stdy.outbox.${id}`;
    this.changed(this.items());
  }

  items(): Item[] {
    const raw = this.key ? this.store()?.getItem(this.key) : null;
    try {
      return raw ? (JSON.parse(raw) as Item[]) : [];
    } catch {
      return [];
    }
  }

  get size(): number {
    return this.count;
  }

  /** A flush stopped for want of a connection in the last `ms`, and none has got through since. */
  failedWithin(ms: number): boolean {
    return this.failedAt > 0 && Date.now() - this.failedAt < ms;
  }

  /** Queue an item, after a request that failed for want of a connection. An answer already waiting with the same
   * id is replaced (it gained its rating). */
  add(item: Item) {
    this.failedAt = Date.now();
    const items = this.items();
    const same = item.kind === "answer" ? items.findIndex((i) => i.kind === "answer" && i.body.client_id === item.body.client_id) : -1;
    if (same >= 0) items[same] = item;
    else items.push(item);
    this.save(items);
  }

  /** Send what's waiting, in order. True when nothing is left. One flush at a time: a second call joins it. */
  flush(): Promise<boolean> {
    this.flushing ??= this.run().finally(() => (this.flushing = null));
    return this.flushing;
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  private async run(): Promise<boolean> {
    let sent = false;
    for (;;) {
      const [item] = this.items(); // read again each time: another tab may have sent or added items
      if (!item) break;
      try {
        await this.send(item, Date.now());
        sent = true;
        this.failedAt = 0;
      } catch (e) {
        const status = e instanceof ApiError ? e.status : 0;
        if (status === 0) this.failedAt = Date.now();
        if (status === 0 || status === 401) break; // no connection, or logged out: keep it, try later
        if (status >= 500 || status === 403) {
          const tries = (item.tries ?? 0) + 1;
          if (tries < SERVER_TRIES) {
            this.replaceHead(item, { ...item, tries });
            break;
          }
        }
        // refused (4xx), or a server error too many times: sending it again won't help
      }
      this.replaceHead(item, null);
    }
    if (sent) this.onSent();
    return this.items().length === 0;
  }

  /** Replace (or remove) the first item, if it's still the one just sent. */
  private replaceHead(item: Item, by: Item | null) {
    const items = this.items();
    if (items.length && JSON.stringify(items[0]) === JSON.stringify(item)) {
      if (by) items[0] = by;
      else items.shift();
      this.save(items);
    }
  }

  private save(items: Item[]) {
    if (!this.key) return;
    this.store()?.setItem(this.key, JSON.stringify(items));
    this.changed(items);
  }

  private changed(items: Item[]) {
    if (items.length === this.count) return;
    this.count = items.length;
    this.listeners.forEach((l) => l());
  }
}

function sendItem(item: Item, now: number): Promise<unknown> {
  const signal = AbortSignal.timeout(TIMEOUT_MS);
  if (item.kind === "answer") {
    const body = { ...item.body, answered_ms_ago: Math.max(0, now - item.answeredAt) };
    return unwrap(api.POST("/api/questions/{uid}/attempts", { params: { path: { uid: item.uid } }, body, signal }));
  }
  return unwrap(
    api.POST("/api/attempts/{attempt_id}/rating", {
      params: { path: { attempt_id: item.attemptId } },
      body: { rating: item.rating },
      signal,
    }),
  );
}

export const outbox = new Outbox(() => (typeof localStorage === "undefined" ? undefined : localStorage), sendItem);

/** How many answers and ratings are waiting for the connection. */
export function useOutboxSize(): number {
  return useSyncExternalStore(outbox.subscribe, () => outbox.size);
}
