import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'

/** A free server sometimes answers one of many requests with an error. One lost model must not cost the whole island. */
export class Patient extends GLTFLoader {
  override load(...[url, onLoad, onProgress, onError]: Parameters<GLTFLoader['load']>) {
    let tries = 0
    const go = () => super.load(url, onLoad, onProgress, error => {
      if (++tries >= 7) onError?.(error)
      else setTimeout(go, 400 * 2 ** tries) // up to about 50 seconds in all, which is a server waking up
    })
    go()
  }
}
