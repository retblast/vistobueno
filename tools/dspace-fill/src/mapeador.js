// Mapeador del rellenador: ficha de VistoBueno (JSON del buzón) → plan
// de relleno determinista. Puro: ni DOM ni red; todo el comportamiento
// se prueba en node sin navegador.

const VBMapeador = (() => {
	// Valor canónico del vocabulario common_rights (la causa del bug
	// http/https documentado en DSPACE_API §11): se selecciona por el
	// TEXTO visible, que es como el combobox de Angular filtra opciones.
	const ACCESO_ABIERTO = "Acceso abierto";

	function valorExtraido(ficha, campo) {
		if (!ficha || !Array.isArray(ficha.extraidos)) return null;
		const item = ficha.extraidos.find((e) => e && e.campo === campo);
		return item ? item.valor : null;
	}

	function valorManual(ficha, campo) {
		if (!ficha || !Array.isArray(ficha.manuales)) return null;
		const item = ficha.manuales.find((m) => m && m.campo === campo);
		return item ? item.valor : null;
	}

	function comoLista(valor) {
		// Una lista de valores (palabras clave) puede llegar como TEXTO con
		// saltos de línea: la pantalla de ficha muestra un valor por línea y
		// el operador lo edita en un textarea, así que el valor vuelve como
		// string. Sin partirlo, las dos palabras clave irían a una sola fila
		// del formulario oficial.
		if (valor === null || valor === undefined) return [];
		if (Array.isArray(valor)) return valor.filter((v) => typeof v === "string" && v.trim());
		if (typeof valor !== "string") return [];
		return valor
			.split("\n")
			.map((v) => v.trim())
			.filter(Boolean);
	}

	function listaPosicional(valor) {
		// Conserva las posiciones: un hueco NO se compacta. El DNI del
		// autor 2 no puede terminar en la fila del autor 1 (US-04).
		if (valor === null || valor === undefined) return [];
		if (Array.isArray(valor)) {
			return valor.map((v) => (typeof v === "string" ? v.trim() : ""));
		}
		return typeof valor === "string" && valor.trim() ? [valor.trim()] : [];
	}

	function normalizarOrcid(valor) {
		if (typeof valor !== "string") return null;
		const texto = valor.trim().replace(/^https?:\/\/(?:www\.)?orcid\.org\/([^/]+)\/?$/i, "$1");
		if (!/^(?:\d{15}[\dX]|\d{4}-\d{4}-\d{4}-\d{3}[\dX])$/i.test(texto)) return null;
		return texto.replace(/-/g, "").toUpperCase().match(/.{4}/g).join("-");
	}

	function checksumOrcidValido(orcid) {
		if (!orcid) return false;
		const digitos = String(orcid).replace(/-/g, "").toUpperCase();
		if (digitos.length !== 16 || !/^\d{15}[\dX]$/.test(digitos)) return false;
		let total = 0;
		for (let i = 0; i < 15; i++) {
			total = (total + parseInt(digitos[i], 10)) * 2;
		}
		const resto = (12 - (total % 11)) % 11;
		const esperado = resto === 10 ? "X" : String(resto);
		return digitos[15] === esperado;
	}

	function construirPlan(ficha, selectores) {
		// Cada operación es independiente: si falta el dato, la operación
		// se omite y queda en el resumen (el toast lo muestra; el
		// operador completa a mano — fallo visible, nunca silencioso).
		//
		// `campo` identifica el dato en el resumen: "texto" no dice qué
		// campo falló (US-15).
		const operaciones = [];
		const omitidos = [];
		const avisos = [];
		const problemas = [];

		const titulo = valorExtraido(ficha, "dc.title");
		if (typeof titulo === "string" && titulo.trim()) {
			operaciones.push({
				tipo: "texto",
				campo: "título",
				selector: selectores.titulo,
				valor: titulo.trim(),
				idioma: "spa",
			});
		} else {
			omitidos.push("título");
		}

		// Autores: la lista conserva las posiciones. Un autor sin nombre
		// es un dato inválido: no se rellena la lista porque el DNI
		// quedaría pegado a la persona equivocada.
		const autores = listaPosicional(valorExtraido(ficha, "dc.contributor.author"));
		const autoresSinNombre = [];
		autores.forEach(function (autor, indice) {
			if (!autor) autoresSinNombre.push(indice + 1);
		});
		if (!autores.length) {
			omitidos.push("autores");
		} else if (autoresSinNombre.length) {
			problemas.push({
				campo: "autores",
				detalle:
					"el autor " +
					autoresSinNombre.join(", ") +
					" no tiene nombre; no se rellenó la lista para no desalinear el DNI",
			});
		} else {
			operaciones.push({
				tipo: "filas",
				campo: "autores",
				selector: selectores.autores,
				valores: autores,
			});
		}

		// Asesor y resumen son campos repetibles en el formulario
		// oficial: se tratan como filas para que una fila sobrante se
		// elimine con el control del widget.
		const asesor = valorExtraido(ficha, "dc.contributor.advisor");
		if (typeof asesor === "string" && asesor.trim()) {
			operaciones.push({
				tipo: "filas",
				campo: "asesor",
				selector: selectores.asesor,
				valores: [asesor.trim()],
			});
		} else {
			omitidos.push("asesor");
		}

		const resumen = valorExtraido(ficha, "dc.description.abstract");
		const resumenEn = valorExtraido(ficha, "dc.description.abstract.en");
		const resumenVals = [];
		const resumenIdiomas = [];
		if (typeof resumen === "string" && resumen.trim()) {
			resumenVals.push(resumen.trim());
			resumenIdiomas.push("spa");
		}
		if (typeof resumenEn === "string" && resumenEn.trim()) {
			resumenVals.push(resumenEn.trim());
			resumenIdiomas.push("eng");
		}
		if (resumenVals.length) {
			operaciones.push({
				tipo: "filas",
				campo: "resumen",
				selector: selectores.resumen,
				valores: resumenVals,
				idiomas: resumenIdiomas,
			});
		} else {
			omitidos.push("resumen");
		}

		// Palabras clave: el campo es repetible y CADA fila lleva su idioma
		// (el formulario oficial tiene un selector de idioma por fila). Las
		// palabras en español y en inglés van en la MISMA operación: si
		// fueran dos, la segunda borraría las filas que escribió la primera
		// (la conciliación de filas quita las sobrantes).
		const palabras = comoLista(valorExtraido(ficha, "dc.subject"));
		const palabrasEn = comoLista(valorExtraido(ficha, "dc.subject.en"));
		const palabrasVals = palabras.concat(palabrasEn);
		if (palabrasVals.length) {
			operaciones.push({
				tipo: "filas",
				campo: "palabras clave",
				selector: selectores.palabrasClave,
				valores: palabrasVals,
				idiomas: palabras
					.map(function () {
						return "spa";
					})
					.concat(
						palabrasEn.map(function () {
							return "eng";
						})
					),
			});
		} else {
			omitidos.push("palabras clave");
		}

		// Índice de contenidos: campo NO repetible del formulario oficial
		// (un solo textarea). El valor son varias líneas (una por entrada).
		const indice = valorExtraido(ficha, "dc.description.tableofcontents");
		if (typeof indice === "string" && indice.trim()) {
			operaciones.push({
				tipo: "texto",
				campo: "índice de contenidos",
				selector: selectores.indice,
				valor: indice.trim(),
				idioma: "spa",
			});
		} else {
			omitidos.push("índice de contenidos");
		}

		// Solo el AÑO del campo de fecha: día y mes son widgets de solo
		// lectura (picker); el operador los elige como siempre.
		const anho = valorExtraido(ficha, "dc.date.issued");
		if (typeof anho === "string" && /^\d{4}$/.test(anho.trim())) {
			operaciones.push({
				tipo: "texto",
				campo: "año de emisión",
				selector: selectores.anho,
				valor: anho.trim(),
			});
		} else if (anho) {
			operaciones.push({
				tipo: "anhoDesdeTexto",
				campo: "año de emisión",
				selector: selectores.anho,
				valor: anho,
			});
		} else {
			omitidos.push("año de emisión");
		}

		// QUALDROP de DNI del autor: filas alineadas por posición con los
		// autores; la opción se identifica por el sufijo renati.author.dni.
		const dnisAutor = listaPosicional(valorManual(ficha, "renati.author.dni"));
		if (dnisAutor.length) {
			if (!autores.length) {
				omitidos.push("DNI del autor");
			} else if (dnisAutor.length !== autores.length) {
				problemas.push({
					campo: "DNI del autor",
					detalle:
						"la ficha trae " +
						dnisAutor.length +
						" DNI para " +
						autores.length +
						" autores: se necesita uno por autor y no se adivina el emparejamiento",
				});
			} else {
				const sinDni = [];
				dnisAutor.forEach(function (dni, indice) {
					if (!dni) sinDni.push(indice + 1);
				});
				if (sinDni.length) {
					problemas.push({
						campo: "DNI del autor",
						detalle: "falta el DNI del autor " + sinDni.join(", "),
					});
				}
				operaciones.push({
					tipo: "qualdrop",
					campo: "DNI del autor",
					selectorMeta: selectores.dniAutorMeta,
					opcionSufijo: "renati.author.dni",
					selectorValor: selectores.dniAutorValor,
					valores: dnisAutor,
				});
			}
		}

		const dniAsesor = comoLista(valorManual(ficha, "renati.advisor.dni"))[0];
		if (dniAsesor) {
			operaciones.push({
				tipo: "qualdrop",
				campo: "DNI del asesor",
				selectorMeta: selectores.dniAsesorMeta,
				opcionSufijo: "renati.advisor.dni",
				selectorValor: selectores.dniAsesorValor,
				valores: [dniAsesor],
			});
		}

		// Presencia en `extraidos` manda aunque el valor sea null o cadena
		// vacía (borrado explícito del operador): en ese caso NO se consulta
		// `manuales`, para que un valor legado no reaparezca. Solo si la
		// clave no existe en `extraidos` se usa el valor legado.
		let orcidCrudo = null;
		let presenteEnExtraidos = false;
		if (ficha && Array.isArray(ficha.extraidos)) {
			const item = ficha.extraidos.find((e) => e && e.campo === "renati.advisor.orcid");
			if (item) {
				presenteEnExtraidos = true;
				orcidCrudo = item.valor;
			}
		}
		if (!presenteEnExtraidos) {
			orcidCrudo = comoLista(valorManual(ficha, "renati.advisor.orcid"))[0];
		}
		// Normalización: acepta ORCID desnudo con o sin guiones y la URL
		// oficial, y lo deja en dddd-dddd-dddd-dddd. Cadena vacía o solo
		// espacios se trata como borrado (no se rellena ni se valida).
		const orcidNormalizado = normalizarOrcid(orcidCrudo);
		if (orcidCrudo !== null && orcidCrudo !== undefined && String(orcidCrudo).trim() !== "") {
			if (orcidNormalizado && checksumOrcidValido(orcidNormalizado)) {
				operaciones.push({
					tipo: "texto",
					campo: "ORCID del asesor",
					selector: selectores.orcidAsesor,
					valor: orcidNormalizado,
				});
			} else {
				avisos.push("ORCID del asesor: formato o dígito de control inválido; se omite el relleno");
				omitidos.push("ORCID del asesor");
			}
		}

		// Fix del bug dc.rights: SIEMPRE se intenta (el default del
		// formulario es el http roto; el vocabulario solo tiene el
		// https canónico). Si el combobox no coopera, el operador lo
		// selecciona a mano como hace hoy — fallo visible en el resumen.
		operaciones.push({
			tipo: "combobox",
			campo: "derechos de acceso",
			selectorInput: selectores.derechosInput,
			selectorListbox: selectores.derechosListbox,
			texto: ACCESO_ABIERTO,
		});

		return { operaciones, omitidos: omitidos, problemas: problemas, avisos: avisos };
	}

	return {
		construirPlan,
		valorExtraido,
		valorManual,
		comoLista,
		listaPosicional,
		ACCESO_ABIERTO,
	};
})();

if (typeof module !== "undefined" && module.exports) {
	module.exports = VBMapeador;
}
