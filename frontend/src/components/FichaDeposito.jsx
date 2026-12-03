import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  CAMPOS_EXTRAIDOS,
  CAMPOS_MANUALES,
  CAMPO_AUTORES,
  CAMPO_ORCID_ASESOR,
  TramiteProtegidoError,
  autoresDe,
  actualizarAutores,
  conciliarFicha,
  construirCuerpoConstancia,
  construirCuerpoFilaRegistro,
  debeMostrarFicha,
  descargarConstancia,
  establecerValor,
  faltantesDe,
  formatearTimestamp,
  generarFilaRegistro,
  leerTramite,
  listaDe,
  planDeDescargas,
  publicarFicha,
  tituloCoincide,
  tituloDe,
  valorDe,
  verificarPapeleo,
} from '../ficha'
import { almacenLocal, borrarResguardo, guardarResguardo, leerResguardo, mensajeResguardo } from '../resguardo'

// Frecuencia del sondeo del buzón (handover S8 §2.3: ~3 s).
const INTERVALO_SONDEO_MS = 3000

// Solo guarda la identidad del trámite, nunca la ficha ni los datos del autor.
const CLAVE_TRAMITE = 'vb-tramite'

function leerReferencia(tipo, hashArchivo) {
  try {
    const guardado = JSON.parse(window[tipo].getItem(CLAVE_TRAMITE))
    return hashArchivo && guardado?.hashArchivo === hashArchivo &&
      typeof guardado.tramiteId === 'string' ? guardado.tramiteId : ''
  } catch {
    return ''
  }
}

function tramiteGuardado(hashArchivo) {
  return leerReferencia('localStorage', hashArchivo) || leerReferencia('sessionStorage', hashArchivo)
}

function guardarTramite(hashArchivo, tramiteId, borrarId = '') {
  for (const tipo of ['localStorage', 'sessionStorage']) {
    try {
      if (hashArchivo && tramiteId) {
        window[tipo].setItem(CLAVE_TRAMITE, JSON.stringify({ hashArchivo, tramiteId }))
      } else if (borrarId && leerReferencia(tipo, hashArchivo) === borrarId) {
        window[tipo].removeItem(CLAVE_TRAMITE)
      }
    } catch {
      // El trámite sigue disponible mientras esta pantalla esté abierta.
    }
  }
}

function FichaDeposito({ data, apiUrl, onBack, hashArchivo = '' }) {
  // Token compartido del buzón (opcional): el backend lo exige solo si está
  // definido (VISTOBUENO_API_TOKEN). En el loopback no hace falta, así que
  // sin VITE_API_TOKEN la SPA sigue hablando sin header.
  const tokenBuzon = import.meta.env.VITE_API_TOKEN || ''
  const fichaInicial = data?.ficha_deposito
  const [resguardo] = useState(() => leerResguardo(almacenLocal(), hashArchivo))
  const [ficha, setFicha] = useState(() => resguardo.ficha ?? fichaInicial)
  const [editada, setEditada] = useState(false)
  const [noSePudoGuardar, setNoSePudoGuardar] = useState(false)
  const [tramiteAnterior] = useState(() => tramiteGuardado(hashArchivo))
  const [fase, setFase] = useState(tramiteAnterior ? 'restaurando' : 'edicion')
  const [error, setError] = useState(null)
  const [aviso, setAviso] = useState(null)
  const [ocupado, setOcupado] = useState(false)
  const [handle, setHandle] = useState('')
  const [tituloRecibido, setTituloRecibido] = useState(null)
  const [timestamp, setTimestamp] = useState('')
  const [filas, setFilas] = useState([])
  const [copiado, setCopiado] = useState(false)
  const [tramiteId, setTramiteId] = useState('')
  const [tramiteMostrado, setTramiteMostrado] = useState(null)
  const [motivo, setMotivo] = useState('')
  const [reemplazo, setReemplazo] = useState(null)
  const timerRef = useRef(null)
  // Reporte ya rechazado por el operador (handle + timestamp). El buzón es
  // "última gana": sin esta marca la app volvería a mostrar el mismo reporte
  // descartado en cada sondeo. Cancelar la espera limpia la marca (el
  // operador puede así volver a ver el estado actual del buzón).
  const rechazadoRef = useRef(null)

  const limpiarEstadoDeposito = useCallback(() => {
    setHandle('')
    setTituloRecibido(null)
    setTimestamp('')
    setFilas([])
    setCopiado(false)
    rechazadoRef.current = null
  }, [])

  const autores = useMemo(() => autoresDe(ficha), [ficha])
  const plan = useMemo(() => planDeDescargas(ficha), [ficha])
  const faltantes = useMemo(() => faltantesDe(ficha), [ficha])
  const bloqueada = ocupado || fase !== 'edicion'
  const camposBloqueados = bloqueada && (ocupado || fase !== 'correccion')

  useEffect(() => {
    if (resguardo.motivo && resguardo.motivo !== 'otro') {
      borrarResguardo(almacenLocal(), hashArchivo, true)
    }
  }, [hashArchivo, resguardo.motivo])

  useEffect(() => {
    if (!editada || !ficha || fase !== 'edicion') return
    setNoSePudoGuardar(!guardarResguardo(almacenLocal(), hashArchivo, ficha))
  }, [editada, fase, hashArchivo, ficha])

  const editar = useCallback((campo, valor) => {
    setFicha((actual) => campo === CAMPO_AUTORES
      ? actualizarAutores(actual, valor)
      : establecerValor(actual, campo, valor))
    setEditada(true)
  }, [])

  // La ficha, la revisión y el depósito vienen de la misma lectura canónica.
  const mostrarTramite = useCallback((tramite) => {
    const deposito = tramite.deposito
    const item = deposito ?? tramite.item_pendiente
    setTramiteMostrado(tramite)
    setEditada(false)
    setFicha(tramite.ficha)
    setTramiteId(tramite.tramite_id)
    setHandle(item?.handle ?? '')
    setTituloRecibido(deposito?.titulo_observado ?? deposito?.titulo ?? null)
    setTimestamp(item?.timestamp ?? '')
    if (item && tramite.inconsistencia) {
      setFase('inconsistente')
    } else if (item && !tramite.confirmacion_vigente) {
      setFase('reconfirmando')
    } else {
      setFase(deposito ? 'recibido' : 'esperando')
    }
  }, [])

  useEffect(() => {
    if (!tramiteAnterior) return undefined
    let activo = true
    leerTramite(apiUrl, tokenBuzon, tramiteAnterior).then((tramite) => {
      if (!activo) return
      if (!tramite) {
        guardarTramite(hashArchivo, '', tramiteAnterior)
        setFase('edicion')
        return
      }
      mostrarTramite(tramite)
      setAviso('Se recuperó el trámite publicado para este documento.')
    }).catch((e) => {
      if (activo) setError(e.message)
    })
    return () => { activo = false }
  }, [apiUrl, hashArchivo, mostrarTramite, tokenBuzon, tramiteAnterior])

  // Sondeo del buzón mientras el panel de espera está abierto.
  useEffect(() => {
    if (fase !== 'esperando' && fase !== 'reconfirmando') return undefined
    let vivo = true
    let sondeando = false
    const sondear = async () => {
      if (sondeando) return
      sondeando = true
      try {
        const tramite = await leerTramite(apiUrl, tokenBuzon, tramiteId)
        if (!vivo) return
        if (!tramite) {
          setError('El trámite ya no está disponible. Compruebe el estado del ítem en DSpace antes de publicar otra ficha.')
          limpiarEstadoDeposito()
          guardarTramite(hashArchivo, '', tramiteId)
          setTramiteId('')
          setFase('edicion')
          return
        }
        setError(null)
        const deposito = tramite.deposito
        if (!deposito && !tramite.item_pendiente) return
        // Reporte ya rechazado por el operador: seguir esperando en silencio.
        const rechazado = rechazadoRef.current
        if (
          rechazado &&
          rechazado.tramiteId === tramiteId &&
          rechazado.revision === tramite.revision &&
          rechazado.handle === deposito?.handle &&
          rechazado.timestamp === deposito?.timestamp
        ) {
          return
        }
        if (fase !== 'reconfirmando' || tramite.inconsistencia || tramite.confirmacion_vigente) {
          mostrarTramite(tramite)
        }
      } catch (e) {
        if (!vivo) return
        setError(`No se pudo consultar el buzón: ${e.message}`)
      } finally {
        sondeando = false
      }
    }
    sondear()
    timerRef.current = setInterval(sondear, INTERVALO_SONDEO_MS)
    return () => {
      vivo = false
      if (timerRef.current) clearInterval(timerRef.current)
    }
  }, [apiUrl, fase, hashArchivo, limpiarEstadoDeposito, mostrarTramite, tokenBuzon, tramiteId])

  const preparar = async (reemplazarId = '') => {
    if (faltantes.length > 0 || bloqueada) return
    setOcupado(true)
    setError(null)
    setAviso(null)
    setReemplazo(null)
    try {
      const anterior = tramiteGuardado(hashArchivo)
      if (anterior && !reemplazarId) {
        const tramite = await leerTramite(apiUrl, tokenBuzon, anterior)
        if ((tramite?.deposito || tramite?.item_pendiente) && rechazadoRef.current?.tramiteId !== anterior) {
          mostrarTramite(tramite)
          setAviso('Se recuperó el depósito de este documento.')
          return
        }
      }
      await verificarPapeleo(apiUrl)
      const publicado = await publicarFicha(apiUrl, ficha, tokenBuzon, reemplazarId)
      guardarTramite(hashArchivo, publicado.tramite_id)
      limpiarEstadoDeposito()
      setTramiteId(publicado.tramite_id)
      setFase('esperando')
      setAviso('Ficha publicada en el buzón. El userscript ya puede leerla.')
    } catch (e) {
      if (e instanceof TramiteProtegidoError) setReemplazo(e)
      else setError(e.message)
    } finally {
      setOcupado(false)
    }
  }

  const cancelarEspera = () => {
    setFase('edicion')
    limpiarEstadoDeposito()
    setTramiteId('')
    setAviso('Se canceló la espera. Puede volver al reporte y abrir esta ficha para retomar el trámite.')
  }

  const retomarArchivado = async () => {
    if (bloqueada) return
    setOcupado(true)
    setError(null)
    setAviso(null)
    try {
      const tramite = await leerTramite(apiUrl, tokenBuzon, reemplazo?.tramiteId)
      if (!tramite?.deposito && !tramite?.item_pendiente) {
        setReemplazo(null)
        setAviso('El buzón no tiene un trámite archivado disponible para retomar.')
        return
      }
      limpiarEstadoDeposito()
      setReemplazo(null)
      mostrarTramite(tramite)
      setAviso('Se abrió la ficha archivada del buzón. Revise el ítem antes de continuar.')
    } catch (e) {
      setError(e.message)
    } finally {
      setOcupado(false)
    }
  }

  // Cotejo del título: si no coincide, el operador decide (nunca a ciegas).
  const tituloCoincideConFicha = useMemo(
    () => tituloCoincide(tituloDe(ficha), tituloRecibido),
    [ficha, tituloRecibido]
  )

  const verificarConfirmacionMostrada = async () => {
    const tramite = await leerTramite(apiUrl, tokenBuzon, tramiteId)
    if (tramite?.confirmacion_vigente && !tramite.inconsistencia &&
        tramite.revision === tramiteMostrado?.revision &&
        tramite.deposito?.revision_confirmada === tramiteMostrado?.deposito?.revision_confirmada &&
        tramite.deposito?.handle === handle && tramite.deposito?.timestamp === timestamp) {
      return true
    }
    setFilas([])
    setCopiado(false)
    setAviso(null)
    if (!tramite) {
      setFase('vencido')
      throw new Error('El trámite ya no está disponible. Vuelva al reporte y compruebe el ítem en DSpace.')
    }
    mostrarTramite(tramite)
    setAviso('El trámite cambió. Revise los datos actualizados antes de continuar.')
    return false
  }

  useEffect(() => {
    if (fase !== 'listo' || ocupado || filas.length === 0) return undefined
    const revisarFila = () => {
      // Otra pestaña pudo conciliar el trámite. La siguiente consulta valida la revisión.
      setFilas([])
      setCopiado(false)
    }
    window.addEventListener('focus', revisarFila)
    return () => window.removeEventListener('focus', revisarFila)
  }, [fase, filas.length, ocupado])

  const aceptar = async () => {
    if (fase !== 'recibido' || !tramiteMostrado || ocupado) return
    setOcupado(true)
    setError(null)
    try {
      if (!await verificarConfirmacionMostrada()) return
      setFase('listo')
      setAviso('Depósito aceptado. Ya puede descargar la constancia y la fila del registro.')
    } catch (e) {
      setError(e.message)
    } finally {
      setOcupado(false)
    }
  }

  const guardarCorreccion = async () => {
    if (ocupado || !tramiteMostrado || !motivo.trim() || faltantes.length) return
    setOcupado(true)
    setError(null)
    try {
      await conciliarFicha(apiUrl, tokenBuzon, {
        tramite_id: tramiteId,
        handle,
        ficha,
        motivo: motivo.trim(),
        revision_esperada: tramiteMostrado.revision,
      })
      setFilas([])
      setEditada(false)
      setMotivo('')
      setFase('reconfirmando')
      setAviso('Corrección guardada.')
    } catch (e) {
      setError(e.message)
    } finally {
      setOcupado(false)
    }
  }

  const cancelarCorreccion = () => {
    setFicha(tramiteMostrado.ficha)
    setMotivo('')
    setEditada(false)
    setError(null)
    setFase(tramiteMostrado.inconsistencia ? 'inconsistente' : 'listo')
  }

  const abrirCorreccion = () => {
    setFilas([])
    setCopiado(false)
    setAviso(null)
    setError(null)
    setFase('correccion')
  }

  const rechazar = () => {
    setFase('edicion')
    rechazadoRef.current = { tramiteId, handle, timestamp, revision: tramiteMostrado.revision }
    setHandle('')
    setTituloRecibido(null)
    setTimestamp('')
    setFilas([])
    setError('El título recibido no coincide con la ficha. No se usó el handle: revise la ficha y prepare de nuevo.')
  }

  const ejecutarPapeleo = async (accion) => {
    if (ocupado || fase !== 'listo') return
    setOcupado(true)
    setError(null)
    try {
      if (await verificarConfirmacionMostrada()) return await accion()
    } catch (e) {
      setFilas([])
      setCopiado(false)
      setError(e.message)
    } finally {
      setOcupado(false)
    }
  }

  const descargar = (indiceAutor, formato) => ejecutarPapeleo(() => {
    const cuerpo = construirCuerpoConstancia(ficha, handle, timestamp, indiceAutor, tramiteId)
    return descargarConstancia(apiUrl, cuerpo, formato, tokenBuzon)
  })

  const pedirFilas = (formato) => {
    const cuerpo = construirCuerpoFilaRegistro(ficha, handle, timestamp, tramiteId)
    return generarFilaRegistro(apiUrl, cuerpo, formato, tokenBuzon)
  }

  const generarFila = (formato) => ejecutarPapeleo(async () => {
    const resultado = await pedirFilas(formato)
    if (formato === 'json') setFilas(resultado)
  })

  const copiarFila = async () => {
    if (ocupado || fase !== 'listo' || filas.length === 0) return
    const filasActualizadas = ejecutarPapeleo(async () => {
      const vigentes = await pedirFilas('json')
      setFilas(vigentes)
      return vigentes
    })
    const texto = filasActualizadas.then((vigentes) => vigentes?.join('\n') ?? '')
    let copiado = false
    try {
      if (navigator.clipboard.write && typeof ClipboardItem !== 'undefined') {
        // Inicie la escritura durante el clic. El contenido llega tras validar el trámite.
        const contenido = texto.then((vigente) => {
          if (!vigente) throw new Error('No hay filas vigentes.')
          return new Blob([vigente], { type: 'text/plain' })
        })
        contenido.catch(() => {})
        await navigator.clipboard.write([new ClipboardItem({ 'text/plain': contenido })])
        copiado = true
      } else {
        const vigente = await texto
        if (vigente) {
          await navigator.clipboard.writeText(vigente)
          copiado = true
        }
      }
    } catch {
      // Si el servidor permitió la consulta, la selección manual sigue disponible.
    }
    if (!await texto) return
    if (copiado) {
      setCopiado(true)
      setTimeout(() => setCopiado(false), 2500)
    } else {
      setError('El navegador no permitió copiar al portapapeles: seleccione el texto de la fila.')
    }
  }

  // Al volver al reporte el resguardo deja de servir: el trámite de esta
  // ficha terminó y no conviene dejar datos personales (DNI, matrícula) en el
  // navegador más tiempo del necesario.
  const volverAlReporte = () => {
    borrarResguardo(almacenLocal(), hashArchivo)
    onBack()
  }

  if (!debeMostrarFicha(data)) {
    return (
      <main>
        <div className="card">
          <h2 className="titulo">Ficha de depósito no disponible</h2>
          <p className="intro">
            La ficha de depósito solo existe cuando el documento cumple el formato (semáforo verde).
          </p>
          <div className="back-action">
            <button type="button" className="btn-validar" onClick={volverAlReporte}>Volver al reporte</button>
          </div>
        </div>
      </main>
    )
  }

  const momento = formatearTimestamp(timestamp)

  return (
    <main>
      <div className="card">
        <h2 className="titulo">Ficha de depósito</h2>
        <p className="intro">
          Revise los datos extraídos del documento y complete los que faltan. La app publica esta
          ficha en el buzón; el userscript rellena el formulario oficial de DSpace con ella. El
          archivo <strong>lo adjunta usted</strong> en el formulario oficial: la app no escribe en
          DSpace.
        </p>
        {!editada && resguardo.ficha && (
          <div className="aviso info" role="status">
            <span className="ejemplos">Se recuperó la ficha guardada en este navegador.</span>
          </div>
        )}
        {!editada && resguardo.motivo && (
          <div className="aviso info" role="status">
            <span className="ejemplos">{mensajeResguardo(resguardo.motivo)}</span>
          </div>
        )}
        {noSePudoGuardar && (
          <div className="aviso info" role="status">
            <span className="ejemplos">La ficha queda en esta pantalla. El navegador no pudo guardar el resguardo.</span>
          </div>
        )}
        {aviso && (
          <div className="aviso ok" role="status">
            <span className="ejemplos">{aviso}</span>
          </div>
        )}
        {error && (
          <div className="aviso error" role="alert">
            <div className="aviso-fila"><strong>No se pudo completar la operación.</strong></div>
            <span className="ejemplos">{error}</span>
          </div>
        )}
      </div>

      {/* ── Datos extraídos del documento ─────────────── */}
      <div className="card">
        <h3 className="subtitulo">Datos extraídos del documento</h3>
        <p className="intro">El motor detectó estos valores: corríjolos si hace falta.</p>
        <div className="ficha-campos">
          {CAMPOS_EXTRAIDOS.map(({ campo, etiqueta, tipo, filas }) => {
            const valor = valorDe(ficha, campo)
            const detectado = ficha?.extraidos?.find((c) => c.campo === campo)?.detectado
            const esOrcid = campo === CAMPO_ORCID_ASESOR
            const id = `extraido-${campo}`
            const texto = Array.isArray(valor) ? valor.join('\n') : (valor ?? '')
            return (
              <div className="campo-ficha" key={campo}>
                <label htmlFor={id}>
                  {etiqueta}
                  {!esOrcid && detectado === false && <span className="opcional"> (no detectado)</span>}
                </label>
                {tipo === 'area' ? (
                  <textarea
                    id={id}
                    rows={filas ?? 4}
                    value={texto}
                    onChange={(e) => editar(campo, e.target.value)}
                    disabled={camposBloqueados}
                  />
                ) : tipo === 'lista' ? (
                  <textarea
                    id={id}
                    rows={3}
                    placeholder="Un valor por línea"
                    value={texto}
                    onChange={(e) => editar(campo, e.target.value.split('\n'))}
                    disabled={camposBloqueados}
                  />
                ) : (
                  <input
                    id={id}
                    type="text"
                    value={texto}
                    aria-describedby={esOrcid ? `${id}-ayuda` : undefined}
                    onChange={(e) => editar(campo, e.target.value)}
                    disabled={camposBloqueados}
                  />
                )}
                {esOrcid && (
                  <p id={`${id}-ayuda`} className="campo-ayuda">
                    {texto
                      ? 'Compruebe que el ORCID corresponde al asesor.'
                      : 'No hay ORCID del asesor. Escríbalo si lo conoce.'}
                  </p>
                )}
              </div>
            )
          })}
        </div>
      </div>

      {/* ── Datos que escribe el operador ─────────────── */}
      <div className="card">
        <h3 className="subtitulo">Datos del operador</h3>
        <p className="intro">
          La matrícula y el DNI del autor se alinean por posición con los autores: una entrada por
          estudiante ({autores.length} autor{autores.length === 1 ? '' : 'es'} en la ficha).
        </p>
        <div className="ficha-campos">
          {CAMPOS_MANUALES.map(({ campo, etiqueta, tipo }) => {
            if (tipo === 'lista-autor') {
              const valores = listaDe(ficha, campo)
              return (
                <fieldset className="campo-ficha campo-autor" key={campo}>
                  <legend>{etiqueta}</legend>
                  {autores.length === 0 && (
                    <p className="campo-ayuda">Primero indique los autores en «Datos extraídos».</p>
                  )}
                  {autores.map((autor, indice) => (
                    <div className="campo-ficha-autor" key={`${campo}-${indice}`}>
                      <label htmlFor={`${campo}-${indice}`}>{autor || `Autor ${indice + 1}`}</label>
                      <input
                        id={`${campo}-${indice}`}
                        type="text"
                        value={valores[indice] ?? ''}
                        onChange={(e) => {
                          const copia = [...valores]
                          copia[indice] = e.target.value
                          editar(campo, copia)
                        }}
                        disabled={camposBloqueados}
                      />
                    </div>
                  ))}
                </fieldset>
              )
            }
            const id = `manual-${campo}`
            return (
              <div className="campo-ficha" key={campo}>
                <label htmlFor={id}>{etiqueta}</label>
                <input
                  id={id}
                  type="text"
                  value={valorDe(ficha, campo) ?? ''}
                  onChange={(e) => editar(campo, e.target.value)}
                  disabled={camposBloqueados}
                />
              </div>
            )
          })}
        </div>
        {faltantes.length > 0 && (
          <div className="aviso warn" role="status">
            <div className="aviso-fila"><strong>Faltan datos para preparar el depósito.</strong></div>
            <span className="ejemplos">{faltantes.join(' ')}</span>
          </div>
        )}
      </div>

      {/* ── Preparar depósito ─────────────────────────── */}
      <div className="card">
        <h3 className="subtitulo">Preparar depósito</h3>
        <p className="intro">
          Publica la ficha en el buzón para que el userscript la lea.
        </p>
        <div className="acciones-form">
          <button
            type="button"
            className="btn-validar"
            onClick={() => preparar()}
            disabled={bloqueada || faltantes.length > 0}
          >
            {fase === 'esperando' ? 'Esperando el depósito…' : 'Preparar depósito'}
          </button>
          {fase === 'edicion' && (
            <button type="button" className="btn-secundario" onClick={retomarArchivado} disabled={ocupado}>
              Retomar trámite archivado
            </button>
          )}
        </div>
        {reemplazo && (
          <div className="aviso warn" role="alert">
            <strong>Hay un ítem archivado asociado al trámite vigente.</strong>
            <p>Ítem: <code>{reemplazo.handle}</code>. Si reemplaza el trámite, se pierde el acceso
              a su papeleo en VistoBueno. Termine ese trámite antes de continuar si aún lo necesita.</p>
            <button type="button" className="btn-secundario"
              onClick={() => preparar(reemplazo.tramiteId)}
              disabled={bloqueada || faltantes.length > 0}>Reemplazar trámite y preparar depósito</button>
            <button type="button" className="btn-secundario" onClick={() => setReemplazo(null)}>Cancelar</button>
          </div>
        )}
        {fase === 'restaurando' && !error && <p role="status">Recuperando el trámite publicado…</p>}
        {fase === 'esperando' && (
          <div className="ficha-espera" role="status" aria-live="polite">
            <span className="spinner" aria-hidden="true"></span>
            <div>
              <strong>Esperando el depósito…</strong>
              <p className="campo-ayuda">
                Abra el formulario oficial de DSpace, adjunte el archivo y pulse «Depositar». El
                userscript rellena los metadatos y avisa por el buzón.
              </p>
            </div>
            <button type="button" className="btn-quitar" onClick={cancelarEspera}>
              Cancelar espera
            </button>
          </div>
        )}
      </div>

      {/* ── Depósito reportado y papeleo ───────────────── */}
      {fase === 'reconfirmando' && (
        <div className="card" role="status">
          <h3 className="subtitulo">
            {tramiteMostrado?.deposito ? 'Esperando la reconfirmación' : 'Esperando la confirmación del ítem'}
          </h3>
          <p>Abra el mismo ítem en DSpace y pulse «Confirmar depósito archivado» en el userscript.</p>
          <p>Handle del ítem: <code>{handle}</code></p>
        </div>
      )}
      {fase === 'correccion' && (
        <div className="card">
          <h3 className="subtitulo">Corregir ficha del depósito</h3>
          <p>Revise los datos con el ítem {handle}. Después de guardar, confirme el mismo ítem en DSpace.</p>
          <label htmlFor="motivo-correccion">Motivo de la corrección</label>
          <input id="motivo-correccion" value={motivo} maxLength={500} disabled={ocupado}
            onChange={(e) => setMotivo(e.target.value)} />
          <div className="acciones-form">
            <button type="button" className="btn-validar" onClick={guardarCorreccion}
              disabled={ocupado || !motivo.trim() || faltantes.length > 0}>Guardar corrección</button>
            <button type="button" className="btn-secundario" onClick={cancelarCorreccion}
              disabled={ocupado}>Cancelar corrección</button>
          </div>
        </div>
      )}
      {(fase === 'recibido' || fase === 'listo' || fase === 'inconsistente') && (
        <div className="card">
          <h3 className="subtitulo">Depósito reportado</h3>
          {!tituloCoincideConFicha && fase === 'recibido' && (
            <div className="aviso warn" role="alert">
              <div className="aviso-fila">
                <strong>El título recibido no coincide con la ficha.</strong>
              </div>
              <span className="ejemplos">
                En la ficha: «{tituloDe(ficha) || '(sin título)'}». Recibido: «{tituloRecibido ?? '(sin título)'}».
                No se usará el handle hasta que usted lo acepte.
              </span>
            </div>
          )}
          <dl className="ficha-datos">
            <dt>Handle del ítem</dt>
            <dd><code>{handle || '(sin handle)'}</code></dd>
            <dt>Título recibido</dt>
            <dd>{tituloRecibido ?? '(sin título)'}</dd>
          </dl>
          <div className="ficha-campos">
            <div className="campo-ficha">
              <label htmlFor="ficha-timestamp">Fecha y hora del depósito (ISO 8601)</label>
              <input
                id="ficha-timestamp"
                type="text"
                value={timestamp}
                readOnly
              />
              <p className="campo-ayuda">
                Del clic «Depositar»: {momento.fecha} {momento.hora}. El servidor conserva esta hora
                como parte del depósito vigente.
              </p>
            </div>
          </div>
          {fase === 'recibido' && (
            <div className="acciones-form">
              <button type="button" className="btn-validar" onClick={aceptar} disabled={ocupado}>Aceptar depósito</button>
              <button type="button" className="btn-secundario" onClick={rechazar} disabled={ocupado}>Rechazar y volver</button>
            </div>
          )}
          {fase === 'inconsistente' && (
            <div className="aviso warn" role="alert">
              <strong>El ítem archivado y la ficha tienen diferencias.</strong>
              <ul>
                {tramiteMostrado.inconsistencia.motivos.map((motivo) => <li key={motivo}>{motivo}</li>)}
              </ul>
              <button type="button" className="btn-secundario" onClick={abrirCorreccion}>
                {tramiteMostrado.deposito ? 'Corregir ficha confirmada' : 'Corregir ficha del ítem'}
              </button>
            </div>
          )}
        </div>
      )}

      {fase === 'listo' && (
        <div className="card">
          <h3 className="subtitulo">Papeleo</h3>
          <p className="intro">
            Una constancia y una fila del registro por estudiante ({plan.total} en total). El archivo
            XLSX oficial de la biblioteca no se escribe desde la app: pegue o copie la fila.
          </p>
          <button type="button" className="btn-secundario" disabled={ocupado}
            onClick={abrirCorreccion}>Corregir ficha confirmada</button>
          <div className="ficha-descargas">
            {plan.constancias.map(({ indice, autor }) => (
              <button
                key={indice}
                type="button"
                className="btn-descarga"
                onClick={() => descargar(indice, 'docx')}
                disabled={ocupado}
              >
                Constancia de {autor || `autor ${indice + 1}`}
              </button>
            ))}
          </div>
          <div className="ficha-descargas">
            {plan.constancias.map(({ indice, autor }) => (
              <button
                key={`zip-${indice}`}
                type="button"
                className="btn-descarga"
                onClick={() => descargar(indice, 'zip')}
                disabled={ocupado}
                title="Constancia del autor + su fila del registro (registro.csv)"
              >
                Paquete de {autor || `autor ${indice + 1}`} (.zip)
              </button>
            ))}
          </div>
          <div className="ficha-descargas">
            <button type="button" className="btn-descarga" onClick={() => generarFila('tsv')} disabled={ocupado}>
              Fila del registro (.tsv)
            </button>
            <button type="button" className="btn-descarga" onClick={() => generarFila('csv')} disabled={ocupado}>
              Fila del registro (.csv)
            </button>
            <button type="button" className="btn-descarga" onClick={() => generarFila('xlsx')} disabled={ocupado}>
              Fila del registro (.xlsx)
            </button>
            <button type="button" className="btn-descarga" onClick={() => generarFila('json')} disabled={ocupado}>
              Ver la fila (texto)
            </button>
          </div>
          {filas.length > 0 && (
            <div className="ficha-filas">
              <div className="ficha-filas-cabecera">
                <strong>Fila del registro</strong>
                <button type="button" className="btn-copiar" onClick={copiarFila} disabled={ocupado}>
                  {copiado ? '¡Copiado!' : 'Copiar fila'}
                </button>
              </div>
              {filas.map((fila, indice) => (
                <pre key={indice}>{fila}</pre>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="back-action">
        <button type="button" className="btn-validar" onClick={volverAlReporte}>Volver al reporte</button>
      </div>
    </main>
  )
}

export default FichaDeposito
