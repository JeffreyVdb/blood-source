import { accountAddress } from '../../app/addresses';

/** The pages that may show something of an organisation, for `forget`. */
export const pagesOf = (name: string) => [
  '/',
  '/explore',
  accountAddress(name),
  `/org${accountAddress(name)}`,
];
