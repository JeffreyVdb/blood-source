import { LANGUAGE } from '#texts/language';
import { later } from './language';

// Apart from language.ts, which every page loads.

const unit = (unit: string) =>
  later(() => new Intl.NumberFormat(LANGUAGE, { style: 'unit', unit, unitDisplay: 'short' }));
const [hours, minutes, seconds] = [unit('hour'), unit('minute'), unit('second')];
const together = later(() => new Intl.ListFormat(LANGUAGE, { type: 'unit', style: 'narrow' }));
/** '1 hr 5 mins'. Seconds only count while there is no hour. */
export const duration = (length: number) => {
  const [h, m, s] = [Math.floor(length / 3600), Math.floor(length / 60) % 60, length % 60];
  const parts = [
    ...(h > 0 ? [hours().format(h)] : []),
    ...(m > 0 ? [minutes().format(m)] : []),
    ...(h === 0 && (s > 0 || m === 0) ? [seconds().format(s)] : []),
  ];
  return together().format(parts);
};
