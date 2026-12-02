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
