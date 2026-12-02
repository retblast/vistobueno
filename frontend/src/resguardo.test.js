import { afterEach, expect, test } from 'vitest'
import { borrarResguardo, guardarResguardo, leerResguardo } from './resguardo'

const hashA = 'a'.repeat(64)
const hashB = 'b'.repeat(64)
const ficha = { extraidos: [], manuales: [{ campo: 'matricula', valor: ['20261234'] }] }

afterEach(() => localStorage.clear())

test('solo restaura el resguardo del mismo hash antes de una hora', () => {
  expect(guardarResguardo(localStorage, hashA, ficha, 100)).toBe(true)
  expect(leerResguardo(localStorage, hashA, 101)).toEqual({ ficha, motivo: null })
  expect(leerResguardo(localStorage, hashB, 101)).toEqual({ ficha: null, motivo: 'otro' })
  expect(leerResguardo(localStorage, hashA, 3600100)).toEqual({ ficha: null, motivo: 'caducado' })
})

test('sin hash no lee ni guarda datos de la ficha', () => {
  expect(guardarResguardo(localStorage, '', ficha)).toBe(false)
  expect(guardarResguardo(localStorage, 'tesis.docx|10', ficha)).toBe(false)
  expect(localStorage.getItem('vb-ficha-deposito')).toBeNull()
  guardarResguardo(localStorage, hashA, ficha)
  expect(leerResguardo(localStorage, '')).toEqual({ ficha: null, motivo: null })
})

test('volver al reporte de otro archivo conserva el resguardo vigente', () => {
  guardarResguardo(localStorage, hashA, ficha)
  borrarResguardo(localStorage, hashB)
  expect(leerResguardo(localStorage, hashA).ficha).toEqual(ficha)
  borrarResguardo(localStorage, hashA)
  expect(localStorage.getItem('vb-ficha-deposito')).toBeNull()
})

test('no restaura el formato anterior basado en el nombre', () => {
  localStorage.setItem('vb-ficha-deposito', JSON.stringify({ clave: 'tesis.docx', ficha }))
  expect(leerResguardo(localStorage, hashA)).toEqual({ ficha: null, motivo: 'version' })
  borrarResguardo(localStorage, hashA, true)
  expect(localStorage.getItem('vb-ficha-deposito')).toBeNull()
})
