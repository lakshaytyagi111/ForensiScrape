/** What the rules can find on a page, besides wallets and e-mail addresses, in the order in which a page shows it */
export const CONTACTS: [string, string][] = [
  ['pgp', 'PGP keys'], ['telegram', 'Telegram'], ['jabber', 'Jabber'], ['session', 'Session'], ['tox', 'Tox'], ['analytics', 'Analytics accounts'],
  ['own_onion', 'Onion addresses that the page gives as its own'], ['leak', 'Possible leaks'], ['software', 'Software'],
]
const ONE: Record<string, string> = {
  crypto: 'Wallet', email: 'E-mail address', pgp: 'PGP key', telegram: 'Telegram', jabber: 'Jabber', session: 'Session', tox: 'Tox', analytics: 'Analytics account',
  own_onion: 'Own onion address', onion: 'Onion address', leak: 'Possible leak', software: 'Software',
}
/** One of them */
export const kindName = (kind: string) => ONE[kind] ?? kind
