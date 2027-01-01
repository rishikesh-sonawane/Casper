/** Optional VRM avatar layer (E6). No model bundled — falls back to the orb. */

import type * as THREE from 'three'
import type { VRM } from '@pixiv/three-vrm'
import type { VRMLipSync } from 'three-vrm-lip-sync'

interface Layer {
  renderer: THREE.WebGLRenderer
  scene: THREE.Scene
  camera: THREE.PerspectiveCamera
  vrm: VRM
  lipSync: VRMLipSync
  frame: number
  observer: ResizeObserver
}

let layer: Layer | null = null

export function configuredVrmUrl(): string | null {
  const url = import.meta.env.VITE_VRM_URL as string | undefined
  return url && url.trim() ? url.trim() : null
}

/** Returns true when a VRM scene was created; false keeps the orb fallback. */
export async function initVrmLayer(container: HTMLElement): Promise<boolean> {
  const url = configuredVrmUrl()
  if (!url) return false
  try {
    const [{ GLTFLoader }, { VRMLoaderPlugin, VRMUtils }, { VRMLipSync }, THREE] =
      await Promise.all([
        import('three/examples/jsm/loaders/GLTFLoader.js'),
        import('@pixiv/three-vrm'),
        import('three-vrm-lip-sync'),
        import('three'),
      ])
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
    renderer.setSize(container.clientWidth || 320, container.clientHeight || 320)
    container.appendChild(renderer.domElement)
    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100)
    camera.position.set(0, 1.35, 2.4)
    scene.add(new THREE.HemisphereLight(0xffffff, 0x333333, 2))

    const loader = new GLTFLoader()
    loader.register((parser) => new VRMLoaderPlugin(parser))
    const gltf = await loader.loadAsync(url)
    const vrm = gltf.userData.vrm as VRM
    VRMUtils.removeUnnecessaryVertices(gltf.scene)
    vrm.scene.rotation.y = Math.PI
    scene.add(vrm.scene)
    const lipSync = await VRMLipSync.create(vrm, { autoRelease: true })

    const clock = new THREE.Clock()
    const tick = () => {
      const delta = clock.getDelta()
      lipSync.update()
      vrm.update(delta)
      renderer.render(scene, camera)
      layer && (layer.frame = requestAnimationFrame(tick))
    }
    const observer = new ResizeObserver(() => {
      const w = container.clientWidth || 320
      const h = container.clientHeight || 320
      renderer.setSize(w, h)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
    })
    observer.observe(container)
    layer = { renderer, scene, camera, vrm, lipSync, frame: 0, observer }
    layer.frame = requestAnimationFrame(tick)
    return true
  } catch (err) {
    console.warn('VRM model unavailable — using orb avatar', err)
    disposeVrmLayer()
    return false
  }
}

/** Drive mouth shapes from a decoded reply buffer (silent: WebAudio already plays it). */
export function feedVrmAudio(ctx: AudioContext, buffer: AudioBuffer): void {
  if (!layer) return
  void import('three-vrm-lip-sync')
    .then(({ createBufferSource }) => layer?.lipSync.attach(createBufferSource(ctx, buffer), { audible: false }))
    .catch(() => {})
}

export function disposeVrmLayer(): void {
  if (!layer) return
  cancelAnimationFrame(layer.frame)
  layer.observer.disconnect()
  layer.lipSync.dispose()
  layer.renderer.dispose()
  layer.renderer.domElement.remove()
  layer = null
}
