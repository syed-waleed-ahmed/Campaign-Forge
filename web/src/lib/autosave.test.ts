import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { useAutosave } from "./autosave";

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

/** Does something and lets what depends on it happen. */
const settle = (action?: () => void) =>
  act(() => {
    action?.();
    return Promise.resolve();
  });

/** A server that answers when the test says so. */
function controlled() {
  const answers: { resolve: () => void; reject: (error: Error) => void }[] = [];
  const save = vi.fn<(value: string) => Promise<void>>(
    () =>
      new Promise<void>((resolve, reject) => void answers.push({ resolve, reject })),
  );
  return { save, answers };
}

it("waits for a pause and then saves the last value once", async () => {
  const save = vi.fn<(value: string) => Promise<void>>(() => Promise.resolve());
  const { result } = renderHook(() => useAutosave(save, 800));
  act(() => result.current.change("a"));
  act(() => void vi.advanceTimersByTime(700));
  act(() => result.current.change("ab"));
  expect(result.current.state.status).toBe("waiting");
  await act(() => vi.advanceTimersByTimeAsync(800));
  expect(save.mock.calls).toEqual([["ab"]]);
  expect(result.current.state.status).toBe("saved");
});

it("sends one request at a time, so that each one knows the last revision", async () => {
  const { save, answers } = controlled();
  const { result } = renderHook(() => useAutosave(save, 100));
  act(() => result.current.change("first"));
  await act(() => vi.advanceTimersByTimeAsync(100));
  act(() => result.current.change("second"));
  await act(() => vi.advanceTimersByTimeAsync(100));
  expect(save).toHaveBeenCalledTimes(1);

  // Someone who waits for everything to be saved waits for both.
  let done = false;
  act(() => void result.current.flush().then(() => (done = true)));
  await settle(() => answers[0]?.resolve());
  expect(save).toHaveBeenCalledTimes(2);
  expect(done).toBe(false);
  await settle(() => answers[1]?.resolve());
  expect(done).toBe(true);
});

it("saves at once when the page is left", async () => {
  const { save } = controlled();
  const { result, unmount } = renderHook(() => useAutosave(save, 800));
  act(() => result.current.change("typed and gone"));
  unmount();
  await settle();
  expect(save).toHaveBeenCalledWith("typed and gone");
});

it("keeps what was not saved and says why", async () => {
  const { save, answers } = controlled();
  const { result } = renderHook(() => useAutosave(save, 100));
  act(() => result.current.change("kept"));
  await act(() => vi.advanceTimersByTimeAsync(100));
  await settle(() => answers[0]?.reject(new ApiError(0, "offline", "No answer")));
  expect(result.current.state).toEqual({ status: "failed", message: "No answer" });
  act(() => void result.current.flush());
  await settle(() => answers[1]?.reject(new ApiError(409, "conflict", "Changed elsewhere")));
  expect(save.mock.calls).toEqual([["kept"], ["kept"]]);
  expect(result.current.state).toEqual({ status: "conflict", message: "Changed elsewhere" });
});
