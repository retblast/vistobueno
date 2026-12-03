// Test de componente del flujo de la ficha de depósito (Actividad 15).
// Runner: vitest con jsdom + @testing-library/react (`npm test`).
//
// La pantalla `FichaDeposito.jsx` monta el trámite completo —editar los
// datos extraídos, completar los del operador, publicar en el buzón,
// esperar el reporte del userscript, aceptar el handle y descargar la
// constancia y la fila del registro— y no tenía ninguna prueba de
// componente: solo existían tests de las funciones puras de `ficha.js`.
//
// Estos tests fijan ese flujo con una API simulada que responde como la
// real (buzón de una ranura, ficha retenida, publicación y papeleo).
// Cada paso del checklist de la Actividad 15
// queda cubierto y reproducible en CI.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

import FichaDeposito from './FichaDeposito.jsx'
import { establecerValor } from '../ficha'

const HANDLE = 'https://hdl.handle.net/123456/1'
const TIMESTAMP = '2026-11-04T10:30:00-05:00'

// Ficha que devuelve `POST /validar` con semáforo verde (valores ya
// corregidos por el motor; los manuales vienen vacíos).
const FICHA = {
  extraidos: [
    { campo: 'dc.title', valor: 'Estrategias ludicas para la motricidad' },
    { campo: 'dc.contributor.author', valor: ['Ana Maria Perez Garcia'] },
    { campo: 'dc.contributor.advisor', valor: 'Mag. Carlos Alberto Rodriguez Miranda' },
    { campo: 'dc.description.abstract', valor: 'Resumen de demostracion.' },
    { campo: 'dc.subject', valor: ['motricidad', 'juego'] },
    { campo: 'dc.date.issued', valor: '2026' },
    { campo: 'escuela', valor: 'ESCUELA PROFESIONAL DE EDUCACION INICIAL' },
  ],
  manuales: [
    { campo: 'matricula', valor: null },
    { campo: 'renati.author.dni', valor: null },
    { campo: 'renati.advisor.dni', valor: null },
    { campo: 'renati.advisor.orcid', valor: null },
  ],
}

const REPORTE_VERDE = {
  semaforo: 'verde',
  resumen: {
    total: 49,
    total_evaluadas: 43,
    reglas_no_aplicables: 6,
    fallidos_error: 0,
    fallidos_warning: 0,
  },
  metadatos: { archivo_nombre: 'tesis.docx', archivo_tamano_bytes: 1024 },
  resultados: [],
  ficha_deposito: FICHA,
}

// Instala una API simulada. `deposito` controla lo que responde el buzón:
// null = todavía no hay depósito, objeto = reporte del userscript.
// `tramites` enumera las identidades que devuelve cada publicación.
function instalarApi({
  deposito = null,
  tramites = ['tramite-1'],
  venceEn = new Date(Date.now() - 60_000).toISOString(),
  firmaLista = true,
  alterarTramite = (tramite) => tramite,
  archivado = null,
  fichaRetenida = null,
} = {}) {
  const llamadas = []
  let publicaciones = 0
  let fichaPublicada = fichaRetenida
  let revision = 0
  let vigente = true
  const retenidoHasta = new Date(Date.now() + 60 * 60 * 1000).toISOString()
  const responder = async (res) => res
  globalThis.fetch = vi.fn(async (url, opciones = {}) => {
    llamadas.push({ url, opciones })
    const ruta = String(url)

    if (ruta === '/configuracion') {
      return { ok: true, json: async () => ({ firma_lista: firmaLista, modelo_listo: true }) }
    }
    if (ruta.endsWith('/reconciliar')) {
      fichaPublicada = JSON.parse(opciones.body).ficha
      revision += 1
      vigente = false
      return { ok: true }
    }
    if (ruta.includes('/ficha-pendiente')) {
      if (archivado && !ruta.includes(`reemplazar_tramite_id=${archivado}`)) {
        return { ok: false, status: 409, json: async () => ({
          detail: { codigo: 'tramite_protegido', tramite_id: archivado, handle: HANDLE },
        }) }
      }
      const indice = Math.min(publicaciones, tramites.length - 1)
      const tramiteId = tramites[indice]
      publicaciones += 1
      fichaPublicada = JSON.parse(opciones.body)
      return {
        ok: true,
        status: 201,
        json: async () => ({
          tramite_id: tramiteId, vence_en: venceEn, retenido_hasta: retenidoHasta,
        }),
        headers: new Headers(),
      }
    }
    if (ruta === '/tramite') {
      const indice = Math.max(0, publicaciones - 1)
      const tramiteId = tramites[Math.min(indice, tramites.length - 1)]
      const respuesta = typeof deposito === 'function' ? deposito({ indice, tramiteId }) : deposito
      if (!fichaPublicada) {
        return { ok: false, status: 404, json: async () => null, headers: new Headers() }
      }
      return {
        ok: true,
        json: async () => alterarTramite({
          tramite_id: tramiteId, ficha: fichaPublicada, retenido_hasta: retenidoHasta,
          deposito: respuesta ? { tramite_id: tramiteId, revision_confirmada: 0, ...respuesta } : null,
          confirmacion_vigente: Boolean(respuesta) && vigente, revision,
        }),
      }
    }
    if (ruta.includes('/constancia')) {
      return {
        ok: true,
        status: 200,
        blob: async () => new Blob(['constancia'], { type: 'application/msword' }),
        headers: new Headers({ 'Content-Disposition': 'attachment; filename="constancia.docx"' }),
      }
    }
    if (ruta.includes('/fila-registro')) {
      if (ruta.includes('formato=json')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ filas: ['titulo\tautor\t20261234'] }),
          headers: new Headers(),
        }
      }
      return {
        ok: true,
        status: 200,
        blob: async () => new Blob(['fila'], { type: 'text/tab-separated-values' }),
        headers: new Headers(),
      }
    }
    return responder({ ok: true, status: 200, json: async () => ({}), headers: new Headers() })
  })
  return llamadas
}

// Los campos del operador alineados por autor (matrícula y DNI del autor)
// son un input por autor: la etiqueta del input es el nombre del autor y el
// id lleva el índice. Selocalizan por id, no por etiqueta.
const campoPorAutor = (container, campo, indice = 0) =>
  container.querySelector(`[id="${campo}-${indice}"]`)

// Rellena los datos del operador: un valor por autor (matrícula y DNI).
function completarDatosOperador(container) {
  fireEvent.change(campoPorAutor(container, 'matricula'), { target: { value: '20261234' } })
  fireEvent.change(campoPorAutor(container, 'renati.author.dni'), {
    target: { value: '87654321' },
  })
}

describe('FichaDeposito — flujo de la Actividad 15', () => {
  beforeEach(() => {
    window.localStorage.clear()
    window.sessionStorage.clear()
    // jsdom no implementa la descarga de archivos ni createObjectURL.
    globalThis.URL.createObjectURL = vi.fn(() => 'blob:mock')
    globalThis.URL.revokeObjectURL = vi.fn()
  })

  afterEach(() => {
    vi.restoreAllMocks()
    window.localStorage.clear()
  })

  it('no muestra la ficha cuando el semáforo es rojo', () => {
    instalarApi()
    render(
      <FichaDeposito
        data={{ ...REPORTE_VERDE, semaforo: 'rojo', ficha_deposito: null }}
        apiUrl=""
        onBack={() => {}}
      />
    )
    expect(screen.getByText(/Ficha de depósito no disponible/i)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Preparar depósito/i })).toBeNull()
  })

  it('muestra los datos extraídos y los del operador', () => {
    instalarApi()
    render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)

    expect(screen.getByRole('heading', { name: /Ficha de depósito/i })).toBeTruthy()
    expect((screen.getByLabelText(/^Título$/i)).value).toBe(
      'Estrategias ludicas para la motricidad'
    )
    expect((screen.getByLabelText(/^Autores$/i)).value).toBe('Ana Maria Perez Garcia')
    expect(screen.getByText(/1 autor en la ficha/i)).toBeTruthy()
  })

  it('bloquea «Preparar depósito» mientras falten matrícula o DNI', async () => {
    instalarApi()
    render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)

    const boton = screen.getByRole('button', { name: /Preparar depósito/i })
    expect(boton).toBeDisabled()
    expect(screen.getByText(/Faltan datos para preparar el depósito/i)).toBeTruthy()
    expect(screen.getByText(/Faltan matrícula\(s\)/i)).toBeTruthy()
    expect(screen.getByText(/Faltan DNI\(s\) de autor/i)).toBeTruthy()
  })

  it('publica la ficha editada en el buzón y abre el panel de espera', async () => {
    const llamadas = instalarApi()
    const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)

    // Editar un valor extraído (paso 3 del checklist).
    fireEvent.change(screen.getByLabelText(/^Título$/i), {
      target: { value: 'Estrategias ludicas revisadas' },
    })

    // Completar los datos del operador (paso 4): un valor por autor.
    completarDatosOperador(container)

    const boton = screen.getByRole('button', { name: /Preparar depósito/i })
    await waitFor(() => expect(boton).not.toBeDisabled())

    fireEvent.click(boton)

    await waitFor(() =>
      // El texto aparece dos veces: el botón cambia de etiqueta y el panel
      // de espera muestra el encabezado. Basta con que exista el panel.
      expect(screen.getAllByText(/Esperando el depósito/i).length).toBeGreaterThan(0)
    )
    expect(screen.getByText(/Ficha publicada en el buzón/i)).toBeTruthy()

    const publicacion = llamadas.find((c) => c.url.includes('/ficha-pendiente'))
    expect(publicacion).toBeTruthy()
    expect(publicacion.opciones.method).toBe('POST')
    const enviado = JSON.parse(publicacion.opciones.body)
    const titulo = enviado.extraidos.find((c) => c.campo === 'dc.title')
    expect(titulo.valor).toBe('Estrategias ludicas revisadas')
    const matriculaEnviada = enviado.manuales.find((c) => c.campo === 'matricula')
    expect(matriculaEnviada.valor).toEqual(['20261234'])
  })

  it('acepta el handle reportado y habilita el papeleo', async () => {
    instalarApi({
      deposito: { handle: HANDLE, titulo: 'Estrategias ludicas para la motricidad', timestamp: TIMESTAMP },
    })
    const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)

    completarDatosOperador(container)

    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Preparar depósito/i })).not.toBeDisabled()
    )
    fireEvent.click(screen.getByRole('button', { name: /Preparar depósito/i }))

    // El panel de espera deja el posto al reporte del userscript.
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Aceptar depósito/i })).toBeTruthy()
    )
    expect(screen.getByText(HANDLE)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /Aceptar depósito/i }))

    await waitFor(() => expect(screen.getByText(/Papeleo/i)).toBeTruthy())
    expect(screen.getByRole('button', { name: /Constancia de Ana Maria Perez Garcia/i })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Fila del registro \(\.tsv\)/i })).toBeTruthy()
  })

  it('avisa cuando el título recibido no coincide con la ficha', async () => {
    instalarApi({
      deposito: { handle: HANDLE, titulo: 'Un titulo completamente distinto', timestamp: TIMESTAMP },
    })
    const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)

    completarDatosOperador(container)

    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Preparar depósito/i })).not.toBeDisabled()
    )
    fireEvent.click(screen.getByRole('button', { name: /Preparar depósito/i }))

    await waitFor(() =>
      expect(screen.getByText(/El título recibido no coincide con la ficha/i)).toBeTruthy()
    )
    // El handle no se usa a ciegas: sigue disponible el botón de rechazo.
    expect(screen.getByRole('button', { name: /Rechazar y volver/i })).toBeTruthy()
  })

  it('ignora un depósito de otro trámite', async () => {
    const llamadas = instalarApi({
      deposito: {
        tramite_id: 'tramite-anterior',
        handle: HANDLE,
        titulo_observado: 'Estrategias ludicas para la motricidad',
        timestamp: TIMESTAMP,
      },
    })
    const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)

    completarDatosOperador(container)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Preparar depósito/i })).not.toBeDisabled()
    )
    fireEvent.click(screen.getByRole('button', { name: /Preparar depósito/i }))

    await waitFor(() =>
      expect(llamadas.some((c) => c.url === '/tramite')).toBe(true)
    )
    expect(screen.queryByRole('button', { name: /Aceptar depósito/i })).toBeNull()
  })

  it('recupera el trámite confirmado del mismo archivo sin publicar otro', async () => {
    const llamadas = instalarApi({
      tramites: ['tramite-1', 'tramite-2'],
      deposito: {
        tramite_id: 'tramite-1',
        handle: HANDLE,
        titulo_observado: 'Estrategias ludicas para la motricidad',
        timestamp: TIMESTAMP,
      },
    })
    const props = { data: REPORTE_VERDE, apiUrl: '', hashArchivo: 'archivo-1', onBack: () => {} }
    const { container, unmount } = render(<FichaDeposito {...props} />)

    completarDatosOperador(container)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Preparar depósito/i })).not.toBeDisabled()
    )
    fireEvent.click(screen.getByRole('button', { name: /Preparar depósito/i }))
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Aceptar depósito/i })).toBeTruthy()
    )
    fireEvent.click(screen.getByRole('button', { name: /Aceptar depósito/i }))
    await waitFor(() => expect(screen.getByText(/Papeleo/i)).toBeTruthy())
    expect(screen.getByText(HANDLE)).toBeTruthy()

    expect(screen.getByRole('button', { name: /Preparar depósito/i })).toBeDisabled()
    expect(campoPorAutor(container, 'matricula')).toBeDisabled()
    unmount()
    window.sessionStorage.clear()
    const recuperada = render(<FichaDeposito {...props} />)
    await screen.findByRole('button', { name: /Aceptar depósito/i })
    expect(screen.queryByText(/Papeleo/i)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Aceptar depósito/i }))
    await screen.findByRole('heading', { name: 'Papeleo' })
    expect(campoPorAutor(recuperada.container, 'matricula')).toHaveValue('20261234')
    expect(llamadas.filter((c) => c.url === '/ficha-pendiente')).toHaveLength(1)
  })

  it('impide publicar cuando falte la firma', async () => {
    const llamadas = instalarApi({ firmaLista: false })
    const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)
    completarDatosOperador(container)
    fireEvent.click(screen.getByRole('button', { name: /Preparar depósito/i }))
    await screen.findByText(/complete la firma y el Modelo B/i)
    expect(llamadas.some(({ url }) => url === '/ficha-pendiente')).toBe(false)
  })

  it('exige una acción explícita antes de reemplazar un ítem archivado', async () => {
    const llamadas = instalarApi({ archivado: 'tramite-anterior' })
    const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)
    completarDatosOperador(container)
    fireEvent.click(screen.getByRole('button', { name: 'Preparar depósito' }))
    const reemplazar = await screen.findByRole('button', { name: 'Reemplazar trámite y preparar depósito' })
    expect(llamadas.filter(({ url }) => url.includes('/ficha-pendiente'))).toHaveLength(1)
    fireEvent.click(reemplazar)
    await screen.findByText(/Ficha publicada en el buzón/)
    expect(llamadas.some(({ url }) => url === '/ficha-pendiente?reemplazar_tramite_id=tramite-anterior')).toBe(true)
  })

  it('retoma un ítem archivado sin referencia local ni datos manuales en la ficha nueva', async () => {
    const fichaRetenida = establecerValor(FICHA, 'matricula', ['20339999'])
    const llamadas = instalarApi({
      fichaRetenida,
      deposito: { handle: HANDLE, titulo: 'Estrategias ludicas para la motricidad', timestamp: TIMESTAMP },
    })
    const props = { data: REPORTE_VERDE, apiUrl: '', hashArchivo: 'otro-docx', onBack: () => {} }
    const { container } = render(<FichaDeposito {...props} />)
    expect(screen.getByRole('button', { name: 'Preparar depósito' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Retomar trámite archivado' }))
    await screen.findByRole('button', { name: 'Aceptar depósito' })
    expect(campoPorAutor(container, 'matricula')).toHaveValue('20339999')
    expect(screen.getByText(HANDLE)).toBeTruthy()
    expect(llamadas.every(({ url }) => url === '/tramite')).toBe(true)
    expect(window.localStorage.getItem('vb-tramite')).toBeNull()
  })

  it('no retoma como archivada una ficha que todavía espera el envío', async () => {
    instalarApi({ fichaRetenida: FICHA })
    render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'Retomar trámite archivado' }))
    await screen.findByText(/no tiene un trámite archivado disponible/)
    expect(screen.queryByRole('button', { name: 'Aceptar depósito' })).toBeNull()
  })

  it('corrige el ítem observado antes de la primera confirmación', async () => {
    const llamadas = instalarApi({
      alterarTramite: (tramite) => ({
        ...tramite, item_pendiente: { handle: HANDLE, timestamp: TIMESTAMP },
        inconsistencia: tramite.revision === 0 ? { motivos: ['Título distinto'] } : null,
      }),
    })
    const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)
    completarDatosOperador(container)
    fireEvent.click(screen.getByRole('button', { name: 'Preparar depósito' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Corregir ficha del ítem' }))
    fireEvent.change(screen.getByLabelText('Motivo de la corrección'), { target: { value: 'Título revisado' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar corrección' }))
    await screen.findByRole('heading', { name: 'Esperando la confirmación del ítem' })
    expect(screen.queryByText(/adjunte el archivo/)).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Papeleo' })).toBeNull()
    const llamada = llamadas.find(({ url }) => url.endsWith('/reconciliar'))
    expect(JSON.parse(llamada.opciones.body)).toMatchObject({ handle: HANDLE, revision_esperada: 0 })
  })

  it('conserva matrícula y DNI del autor que queda al corregir una ficha de dos autores', async () => {
    const autores = ['Ana Maria Perez Garcia', 'Beatriz Ramos Diaz']
    const ficha = establecerValor(FICHA, 'dc.contributor.author', autores)
    const llamadas = instalarApi({
      deposito: { handle: HANDLE, titulo: 'Estrategias ludicas para la motricidad', timestamp: TIMESTAMP },
    })
    const { container } = render(
      <FichaDeposito data={{ ...REPORTE_VERDE, ficha_deposito: ficha }} apiUrl="" onBack={() => {}} />
    )
    completarDatosOperador(container)
    fireEvent.change(campoPorAutor(container, 'matricula', 1), { target: { value: '20261235' } })
    fireEvent.change(campoPorAutor(container, 'renati.author.dni', 1), { target: { value: '87654322' } })
    fireEvent.click(screen.getByRole('button', { name: 'Preparar depósito' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Aceptar depósito' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Corregir ficha confirmada' }))
    fireEvent.change(screen.getByLabelText('Autores'), { target: { value: autores[1] } })
    expect(campoPorAutor(container, 'matricula')).toHaveValue('20261235')
    expect(campoPorAutor(container, 'renati.author.dni')).toHaveValue('87654322')
    fireEvent.change(screen.getByLabelText('Motivo de la corrección'), { target: { value: 'Solo figura la segunda autora' } })
    const guardar = screen.getByRole('button', { name: 'Guardar corrección' })
    expect(guardar).toBeEnabled()
    fireEvent.click(guardar)
    await screen.findByRole('heading', { name: 'Esperando la reconfirmación' })
    const cuerpo = JSON.parse(llamadas.find(({ url }) => url.endsWith('/reconciliar')).opciones.body)
    expect(cuerpo.ficha.manuales.find(({ campo }) => campo === 'matricula').valor).toEqual(['20261235'])
    expect(cuerpo.ficha.manuales.find(({ campo }) => campo === 'renati.author.dni').valor).toEqual(['87654322'])
  })

  it('pide revisar otra vez si la revisión cambia antes de aceptar', async () => {
    let corregida = false
    instalarApi({
      deposito: { handle: HANDLE, titulo: 'Estrategias ludicas para la motricidad', timestamp: TIMESTAMP },
      alterarTramite: (tramite) => corregida ? {
        ...tramite,
        revision: 1,
        deposito: { ...tramite.deposito, revision_confirmada: 1 },
        ficha: establecerValor(tramite.ficha, 'matricula', ['20339999']),
      } : tramite,
    })
    const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)
    completarDatosOperador(container)
    fireEvent.click(screen.getByRole('button', { name: 'Preparar depósito' }))
    const aceptar = await screen.findByRole('button', { name: 'Aceptar depósito' })
    expect(campoPorAutor(container, 'matricula')).toHaveValue('20261234')
    corregida = true
    fireEvent.click(aceptar)
    await screen.findByText(/Revise los datos actualizados/)
    expect(campoPorAutor(container, 'matricula')).toHaveValue('20339999')
    expect(screen.queryByRole('heading', { name: 'Papeleo' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar depósito' }))
    await screen.findByRole('heading', { name: 'Papeleo' })
  })

  it('permite corregir una inconsistencia del ítem archivado antes de aceptar', async () => {
    let reportada = false
    const llamadas = instalarApi({
      deposito: { handle: HANDLE, titulo: 'Estrategias ludicas para la motricidad', timestamp: TIMESTAMP },
      alterarTramite: (tramite) => reportada && tramite.revision === 0 ? {
        ...tramite, inconsistencia: { motivos: ['Título distinto'], revision: 0 },
      } : tramite,
    })
    const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)
    completarDatosOperador(container)
    fireEvent.click(screen.getByRole('button', { name: 'Preparar depósito' }))
    const aceptar = await screen.findByRole('button', { name: 'Aceptar depósito' })
    reportada = true
    fireEvent.click(aceptar)
    await screen.findByText('Título distinto')
    expect(screen.queryByRole('button', { name: 'Aceptar depósito' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Corregir ficha confirmada' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar corrección' }))
    expect(screen.getByText('Título distinto')).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Papeleo' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Corregir ficha confirmada' }))
    fireEvent.change(screen.getByLabelText('Motivo de la corrección'), { target: { value: 'Título revisado' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar corrección' }))
    await screen.findByRole('heading', { name: 'Esperando la reconfirmación' })
    const solicitud = llamadas.find(({ url }) => url.endsWith('/reconciliar'))
    expect(JSON.parse(solicitud.opciones.body)).toMatchObject({ handle: HANDLE, revision_esperada: 0 })
    expect(screen.queryByRole('heading', { name: 'Papeleo' })).toBeNull()
  })

  it('reconcilia una corrección sobre la revisión aceptada y espera reconfirmación', async () => {
    const llamadas = instalarApi({
      deposito: { handle: HANDLE, titulo: 'Estrategias ludicas para la motricidad', timestamp: TIMESTAMP },
    })
    const props = { data: REPORTE_VERDE, apiUrl: '', hashArchivo: 'archivo-1', onBack: () => {} }
    const { container, unmount } = render(<FichaDeposito {...props} />)
    completarDatosOperador(container)
    fireEvent.click(screen.getByRole('button', { name: /Preparar depósito/i }))
    fireEvent.click(await screen.findByRole('button', { name: /Aceptar depósito/i }))
    fireEvent.click(await screen.findByRole('button', { name: 'Corregir ficha confirmada' }))
    fireEvent.change(campoPorAutor(container, 'matricula'), { target: { value: '20261235' } })
    fireEvent.change(screen.getByLabelText('Motivo de la corrección'), { target: { value: 'Error de transcripción' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar corrección' }))
    await screen.findByText(/Corrección guardada/i)
    const llamada = llamadas.find(({ url }) => url.endsWith('/reconciliar'))
    const cuerpo = JSON.parse(llamada.opciones.body)
    expect(cuerpo).toMatchObject({ tramite_id: 'tramite-1', revision_esperada: 0, handle: HANDLE })
    expect(cuerpo.ficha.manuales.find(({ campo }) => campo === 'matricula').valor).toEqual(['20261235'])
    expect(screen.queryByRole('button', { name: /Aceptar depósito/i })).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Papeleo' })).toBeNull()
    expect(screen.getByText(/Abra el mismo ítem en DSpace/)).toBeTruthy()
    expect(screen.queryByText(/adjunte el archivo/)).toBeNull()
    unmount()
    render(<FichaDeposito {...props} />)
    await screen.findByRole('heading', { name: 'Esperando la reconfirmación' })
    expect(screen.getByText(/Abra el mismo ítem en DSpace/)).toBeTruthy()
    expect(screen.queryByText(/adjunte el archivo/)).toBeNull()
  })

  it('descarga la constancia del autor y la fila del registro', async () => {
    const llamadas = instalarApi({
      deposito: { handle: HANDLE, titulo: 'Estrategias ludicas para la motricidad', timestamp: TIMESTAMP },
    })
    const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)

    completarDatosOperador(container)

    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Preparar depósito/i })).not.toBeDisabled()
    )
    fireEvent.click(screen.getByRole('button', { name: /Preparar depósito/i }))
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Aceptar depósito/i })).toBeTruthy()
    )
    fireEvent.click(screen.getByRole('button', { name: /Aceptar depósito/i }))

    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Constancia de Ana Maria Perez Garcia/i })).toBeTruthy()
    )
    fireEvent.click(screen.getByRole('button', { name: /Constancia de Ana Maria Perez Garcia/i }))

    await waitFor(() =>
      expect(llamadas.some((c) => c.url.includes('/constancia'))).toBe(true)
    )
    const peticionConstancia = llamadas.find((c) => c.url.includes('/constancia'))
    const cuerpo = JSON.parse(peticionConstancia.opciones.body)
    expect(cuerpo.handle).toBe(HANDLE)
    expect(cuerpo.timestamp).toBe(TIMESTAMP)
    expect(cuerpo.tramite_id).toBe('tramite-1')
    expect(cuerpo.indice_autor).toBe(0)

    // La fila en JSON se muestra en pantalla para copiar o pegar.
    fireEvent.click(screen.getByRole('button', { name: /Ver la fila \(texto\)/i }))
    await waitFor(() => expect(container.querySelector('.ficha-filas pre')).toBeTruthy())
    expect(container.querySelector('.ficha-filas pre').textContent).toContain('20261234')
  })

  it.each(['revisión nueva', 'conflicto al generar'])('oculta la fila obsoleta al copiar (%s)', async (caso) => {
    let obsoleta = false
    instalarApi({
      deposito: { handle: HANDLE, titulo: 'Estrategias ludicas para la motricidad', timestamp: TIMESTAMP },
      alterarTramite: (tramite) => obsoleta && caso === 'revisión nueva' ? {
        ...tramite, revision: 1, deposito: { ...tramite.deposito, revision_confirmada: 1 },
      } : tramite,
    })
    const responder = globalThis.fetch
    globalThis.fetch = async (url, opciones) => {
      if (obsoleta && caso === 'conflicto al generar' && String(url).includes('/fila-registro')) {
        return { ok: false, status: 409, json: async () => ({ detail: 'La ficha cambió durante la solicitud' }) }
      }
      return responder(url, opciones)
    }
    const escribir = vi.fn()
    vi.stubGlobal('navigator', { clipboard: { writeText: escribir } })
    try {
      const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)
      completarDatosOperador(container)
      fireEvent.click(screen.getByRole('button', { name: 'Preparar depósito' }))
      fireEvent.click(await screen.findByRole('button', { name: 'Aceptar depósito' }))
      fireEvent.click(await screen.findByRole('button', { name: 'Ver la fila (texto)' }))
      const copiar = await screen.findByRole('button', { name: 'Copiar fila' })
      obsoleta = true
      fireEvent.click(copiar)
      await waitFor(() => expect(screen.queryByRole('button', { name: 'Copiar fila' })).toBeNull())
      expect(container.querySelector('.ficha-filas')).toBeNull()
      expect(escribir).not.toHaveBeenCalled()
      if (caso === 'revisión nueva') {
        expect(screen.getByRole('button', { name: 'Aceptar depósito' })).toBeTruthy()
      }
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it.each(['write', 'writeText'])('copia datos vigentes y oculta la vista previa al volver (%s)', async (metodo) => {
    instalarApi({ deposito: { handle: HANDLE, titulo: 'Estrategias ludicas para la motricidad', timestamp: TIMESTAMP } })
    const responder = globalThis.fetch
    let valor = 'fila inicial'
    globalThis.fetch = async (url, opciones) => String(url).includes('/fila-registro?formato=json')
      ? { ok: true, json: async () => ({ filas: [valor] }) }
      : responder(url, opciones)
    const escribir = vi.fn()
    const escribirDuranteClic = vi.fn(async ([item]) => {
      const contenido = await item.formatos['text/plain']
      const lector = new FileReader()
      await new Promise((resolver, rechazar) => {
        lector.onload = resolver
        lector.onerror = rechazar
        lector.readAsText(contenido)
      })
      escribir(lector.result)
    })
    if (metodo === 'write') {
      vi.stubGlobal('ClipboardItem', class {
        constructor(formatos) { this.formatos = formatos }
      })
    }
    const clipboard = metodo === 'write' ? { write: escribirDuranteClic } : { writeText: escribir }
    vi.stubGlobal('navigator', { clipboard })
    try {
      const { container } = render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={() => {}} />)
      completarDatosOperador(container)
      fireEvent.click(screen.getByRole('button', { name: 'Preparar depósito' }))
      fireEvent.click(await screen.findByRole('button', { name: 'Aceptar depósito' }))
      fireEvent.click(await screen.findByRole('button', { name: 'Ver la fila (texto)' }))
      await screen.findByText('fila inicial')
      valor = 'fila actualizada'
      fireEvent.click(screen.getByRole('button', { name: 'Copiar fila' }))
      if (metodo === 'write') expect(escribirDuranteClic).toHaveBeenCalledOnce()
      await waitFor(() => expect(escribir).toHaveBeenCalledWith('fila actualizada'))
      fireEvent.focus(window)
      expect(screen.queryByText('fila actualizada')).toBeNull()
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('edita el ORCID del asesor en extraidos y descarta el valor legado', async () => {
    const llamadas = instalarApi()
    const campo = 'renati.advisor.orcid'
    const ficha = {
      ...FICHA,
      extraidos: [...FICHA.extraidos, { campo, valor: '0000-0002-1825-0097', detectado: true }],
    }
    const { container } = render(
      <FichaDeposito data={{ ...REPORTE_VERDE, ficha_deposito: ficha }} apiUrl="" onBack={() => {}} />
    )
    const orcid = screen.getByLabelText('ORCID del asesor')
    expect(orcid).toHaveValue('0000-0002-1825-0097')
    expect(screen.getByText(/Compruebe que el ORCID corresponde al asesor/)).toBeVisible()
    fireEvent.change(orcid, { target: { value: '' } })
    completarDatosOperador(container)
    fireEvent.click(screen.getByRole('button', { name: /Preparar depósito/i }))
    await waitFor(() => expect(llamadas.some(({ url }) => url.includes('/ficha-pendiente'))).toBe(true))
    const publicada = JSON.parse(llamadas.find(({ url }) => url.includes('/ficha-pendiente')).opciones.body)
    expect(publicada.extraidos.find((item) => item.campo === campo)).toMatchObject({ valor: null, detectado: false })
    expect(publicada.manuales.some((item) => item.campo === campo)).toBe(false)
  })

  it('resguarda la ficha editada y la borra al volver al reporte', async () => {
    const onBack = vi.fn()
    instalarApi()
    render(<FichaDeposito data={REPORTE_VERDE} apiUrl="" onBack={onBack} hashArchivo={'a'.repeat(64)} />)

    fireEvent.change(screen.getByLabelText(/^Título$/i), {
      target: { value: 'Titulo con datos del operador' },
    })

    await waitFor(() =>
      expect(window.localStorage.getItem('vb-ficha-deposito')).toContain('Titulo con datos')
    )

    fireEvent.click(screen.getAllByRole('button', { name: /Volver al reporte/i })[0])
    expect(onBack).toHaveBeenCalled()
    expect(window.localStorage.getItem('vb-ficha-deposito')).toBeNull()
  })
})
