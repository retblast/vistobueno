import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import Configuracion from './Configuracion'

const firma = 'VISTOBUENO_FIRMA'
const clave = 'VISTOBUENO_SMTP_PASSWORD'
const campos = [
  { nombre: firma, etiqueta: 'Nombre para la columna FIRMA', grupo: 'Constancia y registro', tipo: 'texto', modo: 'local', valor: '' },
  { nombre: clave, etiqueta: 'Contraseña SMTP', grupo: 'Correo', tipo: 'secreto', modo: 'local', valor: '', configurado: true, guardado: true },
]
const respuesta = (vista = campos) => new Response(JSON.stringify({
  campos: vista,
  firma_lista: Boolean(vista[0].valor),
  modelo_listo: false,
}), { headers: { 'content-type': 'application/json' } })

afterEach(() => vi.unstubAllGlobals())

test('envía los cambios sin sustituir la contraseña al dejarla vacía', async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce(respuesta())
    .mockResolvedValueOnce(respuesta([{ ...campos[0], valor: 'María Torres' }, campos[1]]))
  vi.stubGlobal('fetch', fetch)
  render(<Configuracion onBack={() => {}} />)
  const campoFirma = await screen.findByLabelText('Nombre para la columna FIRMA')
  const campoClave = screen.getByLabelText('Contraseña SMTP')
  expect(campoClave.value).toBe('')
  fireEvent.change(campoClave, { target: { value: 'borrador' } })
  fireEvent.change(campoClave, { target: { value: '' } })
  fireEvent.change(campoFirma, { target: { value: 'María Torres' } })
  fireEvent.click(screen.getByRole('button', { name: 'Guardar ajustes' }))
  await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Ajustes guardados.'))
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ [firma]: 'María Torres' })
})

test('ofrece recuperar el archivo dañado y vuelve al formulario', async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({
      campos,
      requiere_recuperacion: true,
    }), { headers: { 'content-type': 'application/json' } }))
    .mockResolvedValueOnce(respuesta())
  vi.stubGlobal('fetch', fetch)
  render(<Configuracion onBack={() => {}} />)
  const boton = await screen.findByRole('button', { name: 'Recuperar configuración' })
  expect(screen.queryByLabelText('Nombre para la columna FIRMA')).toBeNull()
  fireEvent.click(boton)
  expect(await screen.findByLabelText('Nombre para la columna FIRMA')).toBeVisible()
  expect(screen.getByRole('status')).toHaveTextContent('Configuración recuperada.')
  expect(fetch.mock.calls[1][0]).toBe('/configuracion/recuperar')
  expect(fetch.mock.calls[1][1].method).toBe('POST')
})

test('pide guardar o descartar los cambios antes de volver', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(respuesta()))
  const onBack = vi.fn()
  render(<Configuracion onBack={onBack} />)
  const campoFirma = await screen.findByLabelText('Nombre para la columna FIRMA')
  fireEvent.change(campoFirma, { target: { value: 'María Torres' } })
  expect(screen.getByRole('button', { name: 'Verificar constancia y registro' })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'Volver a la carga' }))
  expect(onBack).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Guardar y volver' })).toBeEnabled()
  fireEvent.click(screen.getByRole('button', { name: 'Seguir editando' }))
  expect(campoFirma).toHaveValue('María Torres')
  fireEvent.click(screen.getByRole('button', { name: 'Volver a la carga' }))
  fireEvent.click(screen.getByRole('button', { name: 'Descartar y volver' }))
  expect(onBack).toHaveBeenCalledOnce()
})

test('guarda antes de volver y conserva los cambios cuando falla el guardado', async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce(respuesta())
    .mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'No se pudo guardar.' }), {
      status: 500, headers: { 'content-type': 'application/json' },
    }))
    .mockResolvedValueOnce(respuesta([{ ...campos[0], valor: 'María Torres' }, campos[1]]))
  vi.stubGlobal('fetch', fetch)
  const onBack = vi.fn()
  render(<Configuracion onBack={onBack} />)
  const campoFirma = await screen.findByLabelText('Nombre para la columna FIRMA')
  fireEvent.change(campoFirma, { target: { value: 'María Torres' } })
  fireEvent.click(screen.getByRole('button', { name: 'Volver a la carga' }))
  const boton = screen.getByRole('button', { name: 'Guardar y volver' })
  fireEvent.click(boton)
  expect(await screen.findByRole('alert')).toHaveTextContent('No se pudo guardar.')
  expect(campoFirma).toHaveValue('María Torres')
  expect(onBack).not.toHaveBeenCalled()
  fireEvent.click(boton)
  await waitFor(() => expect(onBack).toHaveBeenCalledOnce())
})

test('muestra las vigencias activas al reabrir con reinicio pendiente', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({
    campos,
    reinicio_pendiente: true,
    vigencias_activas: { autorrelleno_seg: 3600, tramite_seg: 86400 },
  }), { headers: { 'content-type': 'application/json' } })))
  render(<Configuracion onBack={() => {}} />)
  expect(await screen.findByText('Reinicio pendiente')).toBeVisible()
  expect(screen.getByText(/trámite 86400/)).toBeVisible()
  expect(screen.getByText(/Termine cualquier depósito en curso/)).toBeVisible()
})
