import { describe, expect, it } from "vitest";
import { ApiError } from "../api/client";
import { isConnectionError, newId, Outbox, type Item } from "./outbox";

function memory() {
  const data = new Map<string, string>();
  return { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) };
}

function answer(clientId: string, rating?: number): Item {
  return { kind: "answer", uid: "q1", body: { response: "A", client_id: clientId, rating }, answeredAt: 1000 };
}

/** An outbox whose sends answer with `results`, in turn (an error is thrown, anything else returned). */
function outboxWith(results: unknown[], store = memory()) {
  const sent: Item[] = [];
  const box = new Outbox(
    () => store,
    async (item) => {
      sent.push(item);
      const r = results.shift();
      if (r instanceof Error) throw r;
      return r;
    },
  );
  box.setUser(1);
  return { box, sent, store };
}

describe("the outbox", () => {
  it("sends in order and empties", async () => {
    const { box, sent } = outboxWith([{}, {}]);
    box.add(answer("a"));
    box.add({ kind: "rating", attemptId: 7, rating: 3 });
    expect(box.size).toBe(2);
    expect(await box.flush()).toBe(true);
    expect(sent.map((i) => i.kind)).toEqual(["answer", "rating"]);
    expect(box.size).toBe(0);
  });

  it("keeps everything without a connection, and sends it later", async () => {
    const { box, sent } = outboxWith([new TypeError("Failed to fetch"), {}, {}]);
    box.add(answer("a"));
    box.add(answer("b"));
    expect(await box.flush()).toBe(false);
    expect(box.size).toBe(2);
    expect(await box.flush()).toBe(true);
    expect(sent.map((i) => i.kind === "answer" && i.body.client_id)).toEqual(["a", "a", "b"]);
  });

  it("an answer waiting gains its rating instead of going twice", () => {
    const { box } = outboxWith([]);
    box.add(answer("a"));
    box.add(answer("a", 3));
    expect(box.items()).toEqual([answer("a", 3)]);
  });

  it("drops what the server refuses, keeps what a lost session holds", async () => {
    const { box } = outboxWith([new ApiError(422, "too old"), new ApiError(401, "logged out")]);
    box.add(answer("a"));
    box.add(answer("b"));
    expect(await box.flush()).toBe(false);
    expect(box.items()).toEqual([answer("b")]);
  });

  it("gives up on a server error after a few tries", async () => {
    const { box } = outboxWith(Array.from({ length: 10 }, () => new ApiError(500, "bug")));
    box.add(answer("a"));
    for (let i = 0; i < 9; i++) expect(await box.flush()).toBe(false);
    expect(box.items()[0].tries).toBe(9);
    expect(await box.flush()).toBe(true);
  });

  it("each user has their own", () => {
    const store = memory();
    const { box } = outboxWith([], store);
    box.add(answer("a"));
    box.setUser(2);
    expect(box.size).toBe(0);
    box.setUser(1);
    expect(box.size).toBe(1);
  });

  it("tells a lost connection from a refusal", () => {
    expect(isConnectionError(new TypeError("Failed to fetch"))).toBe(true);
    expect(isConnectionError(new ApiError(502, "Bad Gateway"))).toBe(true);
    expect(isConnectionError(new ApiError(404, "Not found"))).toBe(false);
  });

  it("makes version 4 UUIDs", () => {
    expect(newId()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  });
});
