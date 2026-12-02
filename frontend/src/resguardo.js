const CLAVE_RESGUARDO = 'vb-ficha-deposito'
const VERSION = 3
const VIGENCIA_MS = 60 * 60 * 1000
const HASH_SHA256 = /^[a-f0-9]{64}$/

export function almacenLocal() {
  try {
    return window.localStorage
  } catch {
    return null
  }
}

export function leerResguardo(almacen, hash, ahora = Date.now()) {
  const sinFicha = (motivo = null) => ({ ficha: null, motivo })
  if (!almacen || !HASH_SHA256.test(hash)) return sinFicha()
  try {
    const crudo = almacen.getItem(CLAVE_RESGUARDO)
    if (!crudo) return sinFicha()
    const guardado = JSON.parse(crudo)
    if (guardado?.version !== VERSION) return sinFicha('version')
    if (!Number.isFinite(guardado.guardado) || guardado.guardado > ahora ||
        ahora - guardado.guardado >= VIGENCIA_MS) {
      return sinFicha('caducado')
    }
    if (guardado.hash !== hash) return sinFicha('otro')
    const secciones = [guardado.ficha?.extraidos, guardado.ficha?.manuales]
    if (!secciones.every((items) =>
      Array.isArray(items) && items.every((item) => typeof item?.campo === 'string'))) {
      return sinFicha('ilegible')
    }
    return { ficha: guardado.ficha, motivo: null }
  } catch {
    return sinFicha('ilegible')
  }
}

export function guardarResguardo(almacen, hash, ficha, ahora = Date.now()) {
  if (!almacen || !HASH_SHA256.test(hash)) return false
  try {
    almacen.setItem(CLAVE_RESGUARDO, JSON.stringify({ version: VERSION, hash, guardado: ahora, ficha }))
    return true
  } catch {
    return false
  }
}

export function borrarResguardo(almacen, hash, soloInvalido = false) {
  const { ficha, motivo } = leerResguardo(almacen, hash)
  if (!ficha && (!motivo || motivo === 'otro')) return
  if (soloInvalido && ficha) return
  try {
    almacen.removeItem(CLAVE_RESGUARDO)
  } catch {
    // El navegador puede impedir el acceso al almacenamiento.
  }
}

const mensajes = {
  version: 'El resguardo pertenece a una versión anterior de VistoBueno y no se recuperó.',
  otro: 'Hay un resguardo de otro documento. Esta ficha usa los datos de la tesis actual.',
  caducado: 'El resguardo venció y no se recuperó.',
  ilegible: 'El resguardo está dañado y no se recuperó.',
}

export const mensajeResguardo = (motivo) => mensajes[motivo]
