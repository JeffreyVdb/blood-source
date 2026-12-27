import { createSignal, flush, onSettled } from 'solid-js';
import { ApiError } from '../../api/client';
import { getStatus, type Status } from '../../api/status';

/** What we know about the server. `status` and `error` stay while a new answer is on its way. */
export interface Knowledge {
  asking: boolean;
  status?: Status;
  error?: ApiError;
}

/** Asks the server for its status, once now and again on `ask`, which ends when the answer shows. */
export function createStatus() {
  const [knowledge, setKnowledge] = createSignal<Knowledge>({ asking: true });
  const left = new AbortController();

  const load = async () => {
    try {
      const status = await getStatus(left.signal);
      setKnowledge({ asking: false, status });
    } catch (error) {
      if (left.signal.aborted) return;
      if (!(error instanceof ApiError)) throw error;
      setKnowledge({ asking: false, error });
    }
  };

  onSettled(() => {
    void load();
    return () => left.abort();
  });

  const ask = async () => {
    if (knowledge().asking) return;
    setKnowledge((known) => ({ ...known, asking: true }));
    await load();
    flush();
  };
  return { knowledge, ask };
}
