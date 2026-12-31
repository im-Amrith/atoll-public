/** Line icons for the pages. Drawn here, so that nothing is loaded from elsewhere. */
const PATHS: Record<string, string> = {
  island: 'M3 19c3-2 6-2 9 0s6 2 9 0M5 16c1-3 4-4 7-4s6 1 7 4M12 12c0-3 .5-5 2-7M14 5c-2-1.500-4-1-5 .5M14 5c2-1 4 0 4.500 2M14 5c-.5 1.500-.3 2.500.5 3.500',
  board: 'M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01',
  ripple: 'M4 12a8 8 0 0 1 14-5l2 2M20 4v5h-5M20 12a8 8 0 0 1-14 5l-2-2M4 20v-5h5',
  week: 'M5 6h14v14H5zM5 10h14M9 3v4M15 3v4M9 15l2 2 4-4',
  import: 'M12 4v11M7.500 11l4.500 4.500 4.500-4.500M4 19h16',
  move: 'M4 5h11v8H9l-3 3v-3H4zM17 10h3v7h-2v3l-3-3h-4',
  talk: 'M4 6h16v12H4zM4 7l8 6 8-6',
  pull: 'M7 8v8M7 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 16a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM17 16V9a3 3 0 0 0-3-3h-3',
}
export const Icon = ({ name }: { name: string }) => <svg className="icon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={PATHS[name]} /></svg>

/** A ring island around its lagoon. */
export const Mark = ({ size = 36 }: { size?: number }) => <svg className="mark-logo" viewBox="0 0 40 40" width={size} height={size} aria-hidden>
  <circle cx="20" cy="20" r="19" fill="#1c6a8c" /><circle cx="20" cy="20" r="11.500" fill="#6fd3cb" />
  <path d="M20 6.500a13.500 13.500 0 1 1-9.500 4" fill="none" stroke="#f3d38a" strokeWidth="6" strokeLinecap="round" />
  <path d="M27 9.500a13.500 13.500 0 0 1 6 7M9 27.500a13.500 13.500 0 0 0 5 4.500" fill="none" stroke="#3f9a63" strokeWidth="3" strokeLinecap="round" /></svg>

/** The same character that the island shows. */
export const Face = ({ kind, look, size = 40 }: { kind: 'ai' | 'person'; look?: string; size?: number }) => look
  ? <img className="face" src={`${import.meta.env.BASE_URL}world/${kind === 'ai' ? `cube-pets/faces/animal-${look}` : `mini-characters/faces/character-${look}`}.png`} alt="" width={size} height={size} /> : null
