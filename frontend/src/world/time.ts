/** The island's clock. Live, it is the server's time, because the clock of this computer can be wrong. In replay it is the slider. */
export const time = { now: () => Date.now(), speed: 1 }
