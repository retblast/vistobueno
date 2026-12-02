import { useEffect, useRef, useState } from 'react'

const cabeceras = { 'X-VistoBueno-Configuracion': '1' }
const grupoConstancia = 'Constancia y registro'
const modo = {
  entorno: 'Configure esta opción en el entorno de arranque.',
  compilacion: 'Configure esta opción antes de compilar el frontend.',
  retirado: 'El depósito actual usa Tampermonkey.',
}

async function consultar(ruta = '', opciones = {}) {
  const respuesta = await fetch('/configuracion' + ruta, {
    ...opciones,
    headers: { ...cabeceras, ...opciones.headers },
    cache: 'no-store',
  })
  const tipo = respuesta.headers.get('content-type') || ''
  const datos = tipo.includes('application/json') ? await respuesta.json() : null
  if (!respuesta.ok || !Array.isArray(datos?.campos)) {
    const detalle = typeof datos?.detail === 'string' ? datos.detail : ''
    throw new Error(detalle || 'No se pudo abrir la configuración local de VistoBueno.')
  }
  return datos
}

function Campo({ campo, value, onChange, disabled }) {
  const { nombre, etiqueta, tipo, externo, guardado, configurado } = campo
  const secreto = tipo === 'secreto'
  const id = `config-${nombre}`
  if (modo[campo.modo]) {
    return (
      <div className="config-campo">
        <span>{etiqueta}</span>
        <small><code>{nombre}</code> · {modo[campo.modo]}</small>
      </div>
    )
  }
  const props = {
    id,
    value: value ?? '',
    disabled: disabled || externo,
    onChange: (event) => onChange(nombre, event.target.value),
  }
  return (
    <div className="config-campo">
      <label htmlFor={id}>{etiqueta}</label>
      {tipo === 'opcion' ? (
        <select {...props}>
          <option value="">Valor predeterminado</option>
          <option value="true">Sí</option>
          <option value="false">No</option>
        </select>
      ) : (
        <input
          {...props}
          type={secreto ? 'password' : tipo === 'url' ? 'url' : 'text'}
          inputMode={['entero', 'puerto', 'numero', 'positivo'].includes(tipo) ? 'decimal' : undefined}
          autoComplete={secreto ? 'new-password' : 'off'}
          placeholder={secreto && configurado ? 'Valor guardado' : undefined}
        />
      )}
      <small>
        <code>{nombre}</code>
        {externo && ' · Reservado para la configuración del administrador.'}
        {campo.modo === 'reinicio' && !externo && ' · Reinicie VistoBueno después de cambiarlo.'}
      </small>
      {guardado && !externo && (
        <button className="btn-vista config-quitar" type="button" disabled={disabled}
          onClick={() => onChange(nombre, null)}>
          {value === null ? 'Se restaurará al guardar' : 'Restaurar valor predeterminado'}
        </button>
      )}
    </div>
  )
}

function valoresIniciales(datos) {
  return Object.fromEntries(datos.campos.map(({ nombre, valor, tipo }) => {
    if (tipo === 'opcion' && valor) {
      return [nombre, ['true', 'yes', '1'].includes(valor.toLowerCase()) ? 'true' : 'false']
    }
    return [nombre, valor]
  }))
}

export default function Configuracion({ onBack, destinoVolver = 'la carga' }) {
  const archivoModelo = useRef(null)
  const salida = useRef(null)
  const [estado, setEstado] = useState(null)
  const [valores, setValores] = useState({})
  const [cambios, setCambios] = useState({})
  const [modelo, setModelo] = useState(null)
  const [ocupado, setOcupado] = useState(false)
  const [mensaje, setMensaje] = useState('')
  const [error, setError] = useState('')
  const [confirmarSalida, setConfirmarSalida] = useState(false)
  const hayAjustes = Object.keys(cambios).length > 0
  const hayCambios = hayAjustes || Boolean(modelo)

  useEffect(() => {
    if (!hayCambios) return
    function avisar(event) {
      event.preventDefault()
      event.returnValue = true
    }
    window.addEventListener('beforeunload', avisar)
    return () => window.removeEventListener('beforeunload', avisar)
  }, [hayCambios])

  useEffect(() => {
    if (confirmarSalida) salida.current?.focus()
  }, [confirmarSalida])

  function cargar(datos) {
    setEstado(datos)
    setValores(valoresIniciales(datos))
    setCambios({})
  }

  useEffect(() => {
    let vigente = true
    consultar()
      .then((datos) => { if (vigente) cargar(datos) })
      .catch((e) => { if (vigente) setError(e.message) })
    return () => { vigente = false }
  }, [])

  function editar(nombre, value) {
    setValores((prev) => ({ ...prev, [nombre]: value }))
    const campo = estado.campos.find((opcion) => opcion.nombre === nombre)
    setCambios((prev) => {
      if (campo?.tipo === 'secreto' && value === '') {
        return Object.fromEntries(Object.entries(prev).filter(([key]) => key !== nombre))
      }
      return { ...prev, [nombre]: value || null }
    })
    setMensaje('')
  }

  async function ejecutar(accion) {
    setOcupado(true)
    setError('')
    setMensaje('')
    try {
      await accion()
    } catch (e) {
      setError(e.message)
    } finally {
      setOcupado(false)
    }
  }

  async function guardarAjustes() {
    const datos = await consultar('', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(cambios),
    })
    cargar(datos)
    setMensaje('Ajustes guardados.')
  }

  async function guardar(event) {
    event.preventDefault()
    const volver = event.nativeEvent.submitter?.value === 'volver'
    await ejecutar(async () => {
      if (hayAjustes) await guardarAjustes()
      if (volver && modelo) await guardarModelo()
      if (volver) onBack()
      else setConfirmarSalida(false)
    })
  }

  function volver() {
    if (hayCambios) setConfirmarSalida(true)
    else onBack()
  }

  async function recuperar() {
    await ejecutar(async () => {
      const datos = await consultar('/recuperar', { method: 'POST' })
      cargar(datos)
      setMensaje('Configuración recuperada. Revise los ajustes guardados en esta pantalla.')
    })
  }

  async function guardarModelo() {
    const datos = new FormData()
    datos.append('archivo', modelo)
    const guardado = await consultar('/modelo-b', { method: 'POST', body: datos })
    setEstado(guardado)
    const nombre = 'VISTOBUENO_PLANTILLA_CONSTANCIA'
    setValores((prev) => ({ ...prev, [nombre]: guardado.campos.find((campo) => campo.nombre === nombre).valor }))
    setCambios((prev) => Object.fromEntries(
      Object.entries(prev).filter(([campo]) => campo !== nombre),
    ))
    archivoModelo.current.value = ''
    setModelo(null)
    setMensaje('Modelo B guardado.')
  }

  const grupos = new Map()
  for (const campo of estado?.campos ?? []) {
    if (!grupos.has(campo.grupo)) grupos.set(campo.grupo, [])
    grupos.get(campo.grupo).push(campo)
  }
  const constancia = grupos.get(grupoConstancia) ?? []
  const ruta = constancia.find((campo) => campo.nombre === 'VISTOBUENO_PLANTILLA_CONSTANCIA')
  const renderCampo = (campo) => (
    <Campo key={campo.nombre} campo={campo} value={valores[campo.nombre]} onChange={editar} disabled={ocupado} />
  )

  return (
    <main className="card configuracion">
      <button className="btn-vista" type="button" onClick={volver} disabled={ocupado}>Volver a {destinoVolver}</button>
      <h2>Configuración de VistoBueno</h2>
      {error && <p role="alert">{error}</p>}
      <p role="status">{mensaje || (!estado && !error ? 'Cargando configuración…' : '')}</p>
      {estado?.requiere_recuperacion && (
        <section>
          <p role="alert">
            El archivo de configuración está dañado. Al recuperar los ajustes se guarda una copia
            local del archivo y se restauran los valores predeterminados.
          </p>
          <button className="btn-vista on" type="button" disabled={ocupado} onClick={recuperar}>
            Recuperar configuración
          </button>
        </section>
      )}
      {estado?.reinicio_pendiente && !estado.requiere_recuperacion && (
        <section role="status">
          <strong>Reinicio pendiente</strong>
          <p>Vigencias activas en segundos: autorrelleno {estado.vigencias_activas.autorrelleno_seg},
            trámite {estado.vigencias_activas.tramite_seg}.</p>
          <p>Termine cualquier depósito en curso y descargue su documentación antes de
            cerrar y volver a abrir VistoBueno.</p>
        </section>
      )}
      {confirmarSalida && hayCambios && (
        <section aria-label="Cambios sin guardar" ref={salida} tabIndex={-1}>
          <p>¿Desea guardar los cambios antes de volver a {destinoVolver}?</p>
          <div className="config-acciones">
            <button className="btn-vista on" type="submit" form="form-configuracion" value="volver" disabled={ocupado}>
              Guardar y volver
            </button>
            <button className="btn-vista" type="button" onClick={onBack} disabled={ocupado}>
              Descartar y volver
            </button>
            <button className="btn-vista" type="button" disabled={ocupado}
              onClick={() => setConfirmarSalida(false)}>Seguir editando</button>
          </div>
        </section>
      )}
      {estado && !estado.requiere_recuperacion && (
        <form id="form-configuracion" onSubmit={guardar}>
          <fieldset>
            <legend>Constancia y registro</legend>
            {constancia.filter((campo) => campo !== ruta).map(renderCampo)}
            <div className="config-campo">
              <label htmlFor="config-modelo">Copia oficial del Modelo B (.docx)</label>
              <input ref={archivoModelo} id="config-modelo" type="file"
                accept=".docx" disabled={ocupado || ruta?.externo}
                onChange={(e) => setModelo(e.target.files[0] || null)} />
              <button className="btn-vista" type="button" disabled={ocupado || !modelo}
                onClick={() => ejecutar(async () => {
                  await guardarModelo()
                  setConfirmarSalida(false)
                })}>Guardar Modelo B</button>
            </div>
            <p>Estado guardado: Firma {estado.firma_lista ? 'lista' : 'pendiente'} · Modelo B {estado.modelo_listo ? 'listo' : 'pendiente'}</p>
            <details>
              <summary>Usar una ruta en el equipo</summary>
              {ruta && renderCampo(ruta)}
            </details>
          </fieldset>
          <details>
            <summary>Ajustes avanzados</summary>
            {[...grupos].filter(([grupo]) => grupo !== grupoConstancia).map(([grupo, campos]) => (
              <details key={grupo}>
                <summary>{grupo}</summary>
                {campos.map(renderCampo)}
              </details>
            ))}
          </details>
          <div className="config-acciones">
            <button className="btn-vista on" type="submit" disabled={ocupado || !hayAjustes}>
              Guardar ajustes
            </button>
            <button className="btn-vista" type="button" disabled={ocupado || hayCambios}
              onClick={() => ejecutar(async () => {
                const datos = await consultar()
                setEstado(datos)
                setMensaje(datos.firma_lista && datos.modelo_listo
                  ? 'La firma y el Modelo B están listos.'
                  : 'Revise los elementos pendientes en Constancia y registro.')
              })}>
              Verificar constancia y registro
            </button>
          </div>
          {hayCambios && (
            <p>Hay cambios sin guardar. La verificación usa los ajustes guardados.</p>
          )}
        </form>
      )}
    </main>
  )
}
