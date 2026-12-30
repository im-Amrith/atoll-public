// One still scene with made-up data, to choose the look. It is not a part of the built site.
import { createRoot } from 'react-dom/client'
import '../src/style.css'
import '../src/world/island.css'
import { COLOURS } from '../src/world/Creature'
import { Island, type World } from '../src/world/Island'

const world: World = {
  beings: [
    { id: 'a', name: 'Asha’s Claude', owner: 'Asha', body: 'crab', colour: COLOURS[0], task: '', icon: '●', word: 'Writing the login page', desk: 178 },
    { id: 'b', name: 'Asha’s helper', owner: 'Asha', body: 'gecko', colour: COLOURS[3], task: '', icon: '✓', word: 'Confirmed', tone: 'good', desk: 137 },
    { id: 'c', name: 'Ravi’s Codex', owner: 'Ravi', body: 'octopus', colour: COLOURS[5], task: '', icon: '✉', word: 'Told, not seen', tone: 'look', desk: 224 },
    { id: 'd', name: 'Meera’s Claude', owner: 'Meera', body: 'puffin', colour: COLOURS[2], task: '', icon: '☾', word: 'Asleep', asleep: true, desk: 324 },
    { id: 'e', name: 'Meera’s tester', owner: 'Meera', body: 'otter', colour: COLOURS[1], task: '', icon: '✋', word: 'Needs a person', tone: 'against', hand: true, desk: 72 },
    { id: 'f', name: 'Ravi’s writer', owner: 'Ravi', body: 'turtle', colour: COLOURS[4], task: '', icon: '●', word: 'Working on the docs', desk: 4 }],
  blocks: [
    { id: '1', subject: 'Hosting', value: 'Render', state: 'agreed' }, { id: '2', subject: 'Database', value: 'Postgres', state: 'agreed' }, { id: '3', subject: 'Release day', value: 'Wednesday', state: 'agreed' },
    { id: '4', subject: 'Sign-in', value: 'Email link', state: 'waiting' }, { id: '5', subject: 'Logo colour', value: 'Blue', state: 'agreed' }, { id: '6', subject: 'App', value: 'Flutter', state: 'disputed' }, { id: '7', subject: 'Support', value: '9 to 6', state: 'waiting' }],
}
createRoot(document.getElementById('root')!).render(<div style={{ height: 'min(100vh, 118vw)' }}><Island world={world} still /></div>)
