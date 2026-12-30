/** The characters by Kenney that an AI or a person can have. The server knows the same names. */
export const PETS = 'fox cat panda penguin bunny koala beaver parrot tiger deer pig lion monkey polar raccoon mouse'.split(' ')
export const PEOPLE = 'female-a male-a female-b male-b female-c male-c female-d male-d female-e male-e female-f male-f'.split(' ')
export const nameOfLook = (look: string) => look === 'polar' ? 'Polar bear' : /^(fe)?male-/.test(look) ? `Person ${PEOPLE.indexOf(look) + 1}` : look[0].toUpperCase() + look.slice(1)
